from flask import Blueprint, request, jsonify, session, current_app, render_template
from flask_login import login_required
from werkzeug.utils import secure_filename
import os
import shutil
import tempfile
import traceback
import zipfile

import geopandas as gpd
import pandas as pd
from shapely import wkt
from shapely.geometry import box

from app.utils.ai_handler import process_user_query
from app.utils.raster_processor import calculate_index, create_raster_visualization, visualize_single_band_raster
from app.utils.map_generator import generate_map_response
from app.utils.style_parser import parse_style_instructions

main_bp = Blueprint('main', __name__)


# -----------------------------------------------
# Helpers
# -----------------------------------------------

def _set_session_geojson(filepath: str, gdf: gpd.GeoDataFrame) -> dict:
    """Store GeoDataFrame path & columns in session and return a standard response."""
    session['current_geojson'] = filepath
    session['gdf_columns'] = list(gdf.columns)
    # Clear raster session when vector is uploaded
    session.pop('current_raster', None)
    session.pop('raster_type', None)
    return {
        'file_type': 'vector',
        'columns': list(gdf.columns),
    }


def _detect_csv_geometry_columns(df: pd.DataFrame):
    """Detect if a CSV has a geometry/WKT column or lat/lon columns."""
    geom_col = next(
        (col for col in df.columns if col.lower() in {'geometry', 'geom', 'wkt', 'the_geom'}),
        None
    )
    if geom_col:
        return 'wkt', geom_col, None, None

    lat_col = next(
        (col for col in df.columns if col.lower() in {'lat', 'latitude', 'y'}),
        None
    )
    lon_col = next(
        (col for col in df.columns if col.lower() in {'lon', 'longitude', 'lng', 'x'}),
        None
    )
    if lat_col and lon_col:
        return 'latlon', None, lat_col, lon_col

    return None, None, None, None


# -----------------------------------------------
# Routes
# -----------------------------------------------

@main_bp.route('/')
def home():
    return render_template('home.html')


@main_bp.route('/gis')
@login_required
def index():
    return render_template('gis/index.html')


@main_bp.route('/api/process-query', methods=['POST'])
@login_required
def process_query():
    data = request.get_json()
    user_message = data.get('message', '')

    try:
        # ============================================================
        # CHECK IF USER IS ASKING ABOUT RASTER DATA
        # ============================================================
        raster_keywords = {
            'raster', 'tif', 'tiff', 'geotiff', 'population', 'elevation', 
            'dem', 'temperature', 'precipitation', 'rainfall', 'density',
            'heatmap', 'heat map', 'grid', 'pixel', 'band', 'single band',
            'thematic', 'continuous', 'surface',
            'ndvi', 'ndwi', 'sawi', 'index', 'calculate'
        }
        is_raster_request = any(kw in user_message.lower() for kw in raster_keywords)

        # Check if we have a raster in session
        has_raster = 'current_raster' in session

        # If user asks about raster and we have one, handle it
        if is_raster_request and has_raster:
            raster_path = session['current_raster']
            raster_type = session.get('raster_type', 'single_band')

            if not os.path.exists(raster_path):
                return jsonify({
                    'ai_response': 'Raster file not found. Please upload it again.',
                    'requires_file': True
                }), 400

            # ── MULTI-BAND RASTER ──
            if raster_type == 'multi_band':
                band_count = session.get('raster_band_count', 0)
                msg_lower = user_message.lower()

                # Detect which index the user wants
                index_type = None
                if 'ndvi' in msg_lower:
                    index_type = 'NDVI'
                elif 'ndwi' in msg_lower:
                    index_type = 'NDWI'
                elif 'sawi' in msg_lower:
                    index_type = 'SAWI'

                if index_type:
                    # Use default Landsat/Sentinel band assignments
                    default_bands = {
                        'NDVI': [4, 3],   # NIR, Red
                        'NDWI': [2, 4],   # Green, NIR
                        'SAWI': [4, 5],   # NIR, SWIR
                    }
                    bands = default_bands[index_type]

                    # Validate bands exist
                    if any(b > band_count for b in bands):
                        return jsonify({
                            'ai_response': f"Cannot calculate {index_type}: requires bands {bands} but raster only has {band_count} bands. Please use the band selection dialog to pick the correct bands.",
                        }), 400

                    try:
                        index_data = calculate_index(raster_path, index_type, bands)
                        image_data = create_raster_visualization(index_data, index_type)
                        return jsonify({
                            'ai_response': f"Here's the **{index_type}** result using bands {bands}.",
                            'map_image': image_data,
                            'raster_visualization': True
                        })
                    except Exception as e:
                        return jsonify({
                            'ai_response': f"Error calculating {index_type}: {str(e)}",
                            'error': str(e)
                        }), 500
                else:
                    # No specific index requested — guide the user
                    return jsonify({
                        'ai_response': f"You have a **multi-band raster** with **{band_count} bands**. I can calculate:\n• **NDVI** — vegetation health\n• **NDWI** — water detection\n• **SAWI** — soil moisture\n\nJust ask, for example: *\"calculate NDVI\"*.",
                    })

            # ── SINGLE-BAND RASTER ──
            # Handle colormap change requests
            colormap_keywords = ['colormap', 'color map', 'color scheme', 'palette', 
                                'viridis', 'plasma', 'inferno', 'magma', 'jet', 'hot', 
                                'cool', 'spring', 'summer', 'autumn', 'winter', 'terrain']
            is_colormap_request = any(kw in user_message.lower() for kw in colormap_keywords)

            if is_colormap_request:
                colormaps = ['viridis', 'plasma', 'inferno', 'magma', 'cividis', 
                            'jet', 'hot', 'cool', 'spring', 'summer', 'autumn', 
                            'winter', 'terrain', 'ocean', 'gist_earth']
                selected_colormap = 'viridis'
                for cmap in colormaps:
                    if cmap in user_message.lower():
                        selected_colormap = cmap
                        break

                try:
                    image_data = visualize_single_band_raster(
                        raster_path, 
                        colormap=selected_colormap,
                        title=f"Raster Visualization ({selected_colormap})"
                    )
                    return jsonify({
                        'ai_response': f"Here's your raster visualization with the **{selected_colormap}** colormap.",
                        'map_image': image_data,
                        'raster_visualization': True
                    })
                except Exception as e:
                    return jsonify({
                        'ai_response': f"Error visualizing raster: {str(e)}",
                        'error': str(e)
                    }), 500

            # Default: show the raster visualization
            try:
                image_data = visualize_single_band_raster(
                    raster_path,
                    title="Raster Visualization"
                )
                return jsonify({
                    'ai_response': "Here's the visualization of your uploaded raster data.",
                    'map_image': image_data,
                    'raster_visualization': True
                })
            except Exception as e:
                return jsonify({
                    'ai_response': f"Error generating raster map: {str(e)}",
                    'error': str(e)
                }), 500

        # ============================================================
        # VECTOR DATA HANDLING (existing logic)
        # ============================================================
        ai_result = process_user_query(
            user_message,
            session.get('gdf_columns', []),
            current_app.config.get('GENAI_API_KEY', '')
        )

        if isinstance(ai_result, tuple) and len(ai_result) == 3:
            ai_response, column_names, action_type = ai_result
        elif isinstance(ai_result, tuple) and len(ai_result) == 2:
            ai_response, column_names = ai_result
            action_type = "GENERAL"
        else:
            ai_response = str(ai_result) if ai_result else "AI error"
            column_names = None
            action_type = "GENERAL"

        # Detect if this is a statistics-only request from the AI
        is_stats_request = (action_type == "ACTION:STATS")

        # -- Auto-detect numeric column for map keywords --
        map_keywords = {'map', 'heatmap', 'visualize', 'show me', 'plot', 'choropleth'}
        is_map_request = any(kw in user_message.lower() for kw in map_keywords)

        if not column_names and is_map_request and not is_stats_request:
            if 'current_geojson' not in session or 'gdf_columns' not in session:
                # Check if user has raster but is asking for vector map
                if has_raster:
                    return jsonify({
                        'ai_response': "You have a raster file uploaded. For raster data, try asking: 'show me the population map' or 'visualize the raster'. Raster data cannot be used for choropleth maps directly.",
                        'has_raster': True
                    })
                return jsonify({
                    'ai_response': "To create a map or show statistics, please upload a GeoJSON, CSV, or Shapefile first.",
                    'requires_file': True
                }), 400

            gdf = gpd.read_file(session['current_geojson'])
            all_cols = gdf.columns.tolist()
            numeric_cols = gdf.select_dtypes(include=['number']).columns.tolist()
            
            # Check if the user mentioned a specific column in their message first
            mentioned_numeric = [col for col in numeric_cols if col.lower() in user_message.lower()]
            mentioned_all = [col for col in all_cols if col.lower() in user_message.lower()]

            if mentioned_numeric:
                column_names = [mentioned_numeric[0]]
                ai_response = f"Creating a map using column '{column_names[0]}'."
            elif mentioned_all:
                column_names = [mentioned_all[0]]
                ai_response = f"Creating a map using column '{column_names[0]}'."
            elif numeric_cols and "not found. Available:" not in ai_response:
                # Fallback to the first numeric column ONLY if no column was mentioned
                # and the AI didn't already report a missing column error
                column_names = [numeric_cols[0]]
                ai_response = f"Creating a map using column '{column_names[0]}'."

        # -- Build response --
        response_data = {'ai_response': ai_response}

        if column_names:
            if 'current_geojson' not in session or 'gdf_columns' not in session:
                return jsonify({
                    'ai_response': "To create a map or show statistics, please upload a GeoJSON, CSV, or Shapefile first.",
                    'requires_file': True
                }), 400

            gdf = gpd.read_file(session['current_geojson'])

            # Generate map if map-related keywords are present (but NOT for stats-only requests)
            if is_map_request and not is_stats_request:
                try:
                    styles = parse_style_instructions(user_message)
                    map_result = generate_map_response(gdf, column_names, styles, user_message)
                    response_data.update(map_result)
                except Exception as map_err:
                    current_app.logger.error("Map generation error: %s", map_err)
                    response_data['map_error'] = str(map_err)

            # Generate statistics for stats requests or if stats keywords are present
            if is_stats_request or any(keyword in user_message.lower() for keyword in {'statistics', 'stats', 'describe'}):
                stats = {}
                for col in column_names:
                    if col in gdf.columns and pd.api.types.is_numeric_dtype(gdf[col]):
                        stats[col] = gdf[col].describe().to_dict()
                    else:
                        stats[col] = f"Column '{col}' not numeric or missing"
                response_data['statistics'] = stats

        return jsonify(response_data)

    except Exception as e:
        current_app.logger.error("Server error in process_query: %s", e)
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@main_bp.route('/api/upload-file', methods=['POST'])
@login_required
def upload_file():
    if 'file' not in request.files:
        return jsonify({'error': 'No file selected'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400

    try:
        filename = secure_filename(file.filename)
        upload_dir = current_app.config['UPLOAD_FOLDER']
        os.makedirs(upload_dir, exist_ok=True)
        filepath = os.path.join(upload_dir, filename)
        file.save(filepath)

        filename_lower = filename.lower()

        # -- GeoJSON --
        if filename_lower.endswith(('.geojson', '.json')):
            gdf = gpd.read_file(filepath)
            return jsonify({
                'message': 'GeoJSON uploaded successfully',
                **_set_session_geojson(filepath, gdf)
            })

        # -- CSV (with lat/lon OR WKT geometry) --
        elif filename_lower.endswith('.csv'):
            df = pd.read_csv(filepath)

            csv_type, geom_col, lat_col, lon_col = _detect_csv_geometry_columns(df)

            if csv_type == 'wkt':
                df[geom_col] = df[geom_col].apply(
                    lambda x: wkt.loads(x) if pd.notna(x) and str(x).strip() else None
                )
                df = df[df[geom_col].notna()].copy()
                if df.empty:
                    return jsonify({'error': 'No valid WKT geometry found in CSV'}), 400

                gdf = gpd.GeoDataFrame(df, geometry=geom_col, crs="EPSG:4326")

                if geom_col != 'geometry':
                    gdf = gdf.drop(columns=[geom_col])

                temp_geojson_path = filepath.replace('.csv', '.geojson')
                gdf.to_file(temp_geojson_path, driver='GeoJSON')

                return jsonify({
                    'message': 'CSV with WKT geometry converted to GeoJSON',
                    **_set_session_geojson(temp_geojson_path, gdf)
                })

            elif csv_type == 'latlon':
                gdf = gpd.GeoDataFrame(
                    df,
                    geometry=gpd.points_from_xy(df[lon_col], df[lat_col]),
                    crs="EPSG:4326"
                )
                temp_geojson_path = filepath.replace('.csv', '.geojson')
                gdf.to_file(temp_geojson_path, driver='GeoJSON')

                return jsonify({
                    'message': 'CSV with coordinates converted to points',
                    **_set_session_geojson(temp_geojson_path, gdf)
                })

            else:
                return jsonify({
                    'error': 'CSV must contain either a WKT geometry column (geometry/geom/wkt/the_geom) or Latitude and Longitude columns'
                }), 400

        # -- Zipped Shapefile Or Raster Bands --
        elif filename_lower.endswith('.zip'):
            temp_dir = tempfile.mkdtemp()
            try:
                with zipfile.ZipFile(filepath, 'r') as zip_ref:
                    zip_ref.extractall(temp_dir)

                # Look for shapefile
                shp_file = next(
                    (os.path.join(temp_dir, f) for f in os.listdir(temp_dir) if f.endswith('.shp')),
                    None
                )
                
                # Look for TIF files
                tif_files = [f for f in os.listdir(temp_dir) if f.lower().endswith(('.tif', '.tiff'))]

                if shp_file:
                    gdf = gpd.read_file(shp_file)
                    output_geojson = os.path.join(upload_dir, os.path.splitext(filename)[0] + '.geojson')
                    gdf.to_file(output_geojson, driver='GeoJSON')

                    return jsonify({
                        'message': 'Shapefile (zip) uploaded and converted to GeoJSON',
                        **_set_session_geojson(output_geojson, gdf)
                    })
                
                elif tif_files:
                    import rasterio
                    
                    # Sort files so bands are stacked in alphabetical order (e.g., B1, B2, B3)
                    tif_files.sort()
                    band_count = len(tif_files)
                    
                    # Read metadata from the first file
                    first_file = os.path.join(temp_dir, tif_files[0])
                    with rasterio.open(first_file) as src0:
                        meta = src0.meta
                        
                    # Update metadata to hold multiple bands
                    meta.update(count=band_count)
                    
                    stacked_filename = os.path.splitext(filename)[0] + '_stacked.tif'
                    stacked_filepath = os.path.join(upload_dir, stacked_filename)
                    
                    # Stack all individual files into one single multi-band raster
                    with rasterio.open(stacked_filepath, 'w', **meta) as dst:
                        for idx, layer in enumerate(tif_files, start=1):
                            with rasterio.open(os.path.join(temp_dir, layer)) as src:
                                dst.write_band(idx, src.read(1))
                                
                    # Store the new stacked raster in session
                    session['current_raster'] = stacked_filepath
                    session['raster_type'] = 'multi_band'
                    session['raster_band_count'] = band_count
                    session.pop('current_geojson', None)  # clear vector session

                    return jsonify({
                        'message': f'Successfully stacked {band_count} raster bands! Do you want to calculate **NDVI**, **NDWI**, or **SAWI**?',
                        'file_type': 'raster_multi_band',
                        'band_count': band_count,
                        'raster_type': 'multispectral'
                    })

                else:
                    return jsonify({'error': 'No .shp or .tif files found in the zip'}), 400

            finally:
                shutil.rmtree(temp_dir, ignore_errors=True)

        # -- Raster (GeoTIFF) --
        elif filename_lower.endswith(('.tif', '.tiff')):
            import rasterio

            with rasterio.open(filepath) as src:
                band_count = src.count
                bounds = src.bounds
                crs_info = str(src.crs) if src.crs else "Unknown"

            # Single-band raster (like population data) -> auto-visualize
            if band_count == 1:
                try:
                    image_data = visualize_single_band_raster(filepath)

                    # Store raster in Flask session (not just JS sessionStorage!)
                    session['current_raster'] = filepath
                    session['raster_type'] = 'single_band'
                    session['raster_band_count'] = 1

                    return jsonify({
                        'message': 'Single-band raster uploaded and visualized successfully.',
                        'file_type': 'raster_single_band',
                        'band_count': 1,
                        'image_data': image_data,
                        'raster_type': 'thematic',
                        'bounds': {
                            'left': bounds.left,
                            'bottom': bounds.bottom,
                            'right': bounds.right,
                            'top': bounds.top
                        },
                        'crs': crs_info
                    })
                except Exception as viz_err:
                    # Still store in session even if viz fails
                    session['current_raster'] = filepath
                    session['raster_type'] = 'single_band'
                    session['raster_band_count'] = 1

                    return jsonify({
                        'message': 'Single-band raster uploaded.',
                        'file_type': 'raster_single_band',
                        'band_count': 1,
                        'raster_type': 'thematic',
                        'warning': f'Visualization failed: {str(viz_err)}'
                    })

            # Multi-band raster (like satellite imagery) -> ask for indices
            else:
                session['current_raster'] = filepath
                session['raster_type'] = 'multi_band'
                session['raster_band_count'] = band_count
                session.pop('current_geojson', None)  # Clear vector session to avoid conflicts

                return jsonify({
                    'message': f'Multi-band raster uploaded successfully ({band_count} bands found)! Do you want to calculate **NDVI**, **NDWI**, or **SAWI**?',
                    'file_type': 'raster_multi_band',
                    'band_count': band_count,
                    'raster_type': 'multispectral'
                })

        else:
            return jsonify({
                'error': 'Unsupported file type. Use GeoJSON, CSV (with lat/lon or WKT geometry), Shapefile (.zip), or GeoTIFF.'
            }), 400

    except Exception as e:
        current_app.logger.error("Upload error: %s", e)
        traceback.print_exc()
        return jsonify({'error': f'File processing error: {str(e)}'}), 500


@main_bp.route('/api/calculate-raster-index', methods=['POST'])
@login_required
def calculate_raster_index():
    data = request.get_json()

    # Read raster path from session instead of trusting client input
    raster_path = session.get('current_raster')
    if not raster_path or not os.path.exists(raster_path):
        return jsonify({'error': 'No raster file in session. Please upload again.'}), 400

    try:
        index_data = calculate_index(
            raster_path,
            data['index_type'],
            data['bands']
        )
        image_data = create_raster_visualization(index_data, data['index_type'])

        return jsonify({
            'index_type': data['index_type'],
            'image_data': image_data
        })

    except Exception as e:
        current_app.logger.error("Raster index error: %s", e)
        traceback.print_exc()
        return jsonify({'error': f'Internal server error: {str(e)}'}), 500


@main_bp.route('/api/visualize-raster', methods=['POST'])
@login_required
def visualize_raster():
    """Endpoint to visualize a single-band raster with custom colormap."""
    data = request.get_json()
    raster_path = data.get('raster_path')
    colormap = data.get('colormap', 'viridis')

    if not raster_path or not os.path.exists(raster_path):
        return jsonify({'error': 'Raster file not found'}), 400

    try:
        image_data = visualize_single_band_raster(raster_path, colormap=colormap)
        return jsonify({
            'image_data': image_data,
            'colormap': colormap
        })
    except Exception as e:
        current_app.logger.error("Raster visualization error: %s", e)
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500
