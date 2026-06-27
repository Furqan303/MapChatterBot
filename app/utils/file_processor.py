import os
import zipfile
import tempfile
import geopandas as gpd
import pandas as pd
import rasterio
from shapely import wkt
from werkzeug.utils import secure_filename
from flask import current_app

def get_file_type(filename):
    """Determine file type based on extension"""
    ext = filename.split('.')[-1].lower()

    if ext in ['geojson', 'json']:
        return 'geojson'
    elif ext in ['csv']:
        return 'csv'
    elif ext in ['shp', 'shx', 'dbf', 'prj']:
        return 'shapefile'
    elif ext in ['tif', 'tiff']:
        return 'raster'
    elif ext == 'zip':
        return 'shapefile'  
    else:
        raise ValueError(f"Unsupported file extension: {ext}")

def _detect_csv_geometry_columns(df: pd.DataFrame):
    """Detect if a CSV has a geometry/WKT column or lat/lon columns."""
    # Check for WKT geometry column
    geom_col = next(
        (col for col in df.columns if col.lower() in {'geometry', 'geom', 'wkt', 'the_geom'}),
        None
    )
    if geom_col:
        return 'wkt', geom_col, None, None

    # Check for lat/lon columns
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

def process_uploaded_file(file):
    try:
        filename = secure_filename(file.filename)
        file_type = get_file_type(filename)
        upload_dir = current_app.config['UPLOAD_FOLDER']
        os.makedirs(upload_dir, exist_ok=True)

        if file_type == 'shapefile':
            # Handle shapefile (zipped or individual files)
            temp_dir = tempfile.mkdtemp()
            filepath = os.path.join(temp_dir, filename)
            file.save(filepath)

            # If it's a zip file, extract it
            if filename.endswith('.zip'):
                with zipfile.ZipFile(filepath, 'r') as zip_ref:
                    zip_ref.extractall(temp_dir)
                # Find the .shp file
                shp_file = None
                for f in os.listdir(temp_dir):
                    if f.endswith('.shp'):
                        shp_file = os.path.join(temp_dir, f)
                        break
                if not shp_file:
                    raise ValueError("No .shp file found in the uploaded zip")
                gdf = gpd.read_file(shp_file)
            else:
                # Handle individual shapefile component
                gdf = gpd.read_file(filepath)

            # Save as GeoJSON for consistency
            output_path = os.path.join(upload_dir, os.path.splitext(filename)[0] + '.geojson')
            gdf.to_file(output_path, driver='GeoJSON')
            return {
                'message': 'Shapefile uploaded and converted to GeoJSON',
                'filepath': output_path,
                'columns': list(gdf.columns),
                'file_type': 'vector'
            }

        elif file_type == 'csv':
            # Handle CSV files (lat/lon or WKT geometry)
            filepath = os.path.join(upload_dir, filename)
            file.save(filepath)

            df = pd.read_csv(filepath)
            csv_type, geom_col, lat_col, lon_col = _detect_csv_geometry_columns(df)

            if csv_type == 'wkt':
                # Parse WKT geometry column
                df[geom_col] = df[geom_col].apply(
                    lambda x: wkt.loads(x) if pd.notna(x) and str(x).strip() else None
                )
                df = df[df[geom_col].notna()].copy()
                if df.empty:
                    raise ValueError("No valid WKT geometry found in CSV")

                gdf = gpd.GeoDataFrame(df, geometry=geom_col, crs="EPSG:4326")
                if geom_col != 'geometry':
                    gdf = gdf.drop(columns=[geom_col])

                output_path = os.path.join(upload_dir, filename.replace('.csv', '.geojson'))
                gdf.to_file(output_path, driver='GeoJSON')

                return {
                    'message': 'CSV with WKT geometry converted to GeoJSON',
                    'filepath': output_path,
                    'columns': list(gdf.columns),
                    'file_type': 'vector'
                }

            elif csv_type == 'latlon':
                gdf = gpd.GeoDataFrame(
                    df,
                    geometry=gpd.points_from_xy(df[lon_col], df[lat_col]),
                    crs="EPSG:4326"
                )
                output_path = os.path.join(upload_dir, filename.replace('.csv', '.geojson'))
                gdf.to_file(output_path, driver='GeoJSON')

                return {
                    'message': 'CSV with coordinates converted to points',
                    'filepath': output_path,
                    'columns': list(gdf.columns),
                    'file_type': 'vector'
                }

            else:
                raise ValueError(
                    "CSV must contain either a WKT geometry column (geometry/geom/wkt/the_geom) "
                    "or Latitude and Longitude columns"
                )

        elif file_type == 'raster':
            # Handle raster files
            filepath = os.path.join(upload_dir, filename)
            file.save(filepath)

            with rasterio.open(filepath) as src:
                return {
                    'message': 'Raster file uploaded successfully',
                    'filepath': filepath,
                    'file_type': 'raster',
                    'band_count': src.count
                }

        else:  # GeoJSON
            filepath = os.path.join(upload_dir, filename)
            file.save(filepath)
            gdf = gpd.read_file(filepath)
            return {
                'message': 'GeoJSON file uploaded successfully',
                'filepath': filepath,
                'columns': list(gdf.columns),
                'file_type': 'vector'
            }

    except Exception as e:
        raise ValueError(f"Error processing file: {str(e)}")
