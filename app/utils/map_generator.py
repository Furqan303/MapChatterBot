import matplotlib.pyplot as plt
from matplotlib.patches import Patch
import geopandas as gpd
import pandas as pd
from io import BytesIO
import base64
import matplotlib
matplotlib.use('Agg')  
import folium
from folium.plugins import HeatMap, Draw, Fullscreen, MeasureControl
import mapclassify
import branca.colormap as cm
import numpy as np
from shapely.geometry import mapping

def generate_map_response(gdf, columns, styles, user_message):
    """Main function to generate appropriate map response based on user request"""
    response = {}

    # Work on a copy to avoid modifying original
    gdf = gdf.copy()

    # Clean data by filling NaN values
    for col in columns:
        if col in gdf.columns:
            if gdf[col].dtype in ['float64', 'int64']:
                gdf[col] = gdf[col].fillna(0)

    if "heatmap" in user_message.lower() or "density" in user_message.lower():
        response['map_html'] = create_heatmap(gdf, columns[0])
    elif "interactive" in user_message.lower() or "dynamic" in user_message.lower():
        response['map_html'] = create_interactive_map(gdf, columns[0], user_message)
    else:
        response['map_image'] = create_static_map(gdf, columns[0], styles, user_message)

    return response

def create_heatmap(gdf, column):
    """Generate a heatmap with error handling and null checks - FIXED"""
    try:
        # Validate input
        if gdf.empty or column not in gdf.columns:
            raise ValueError("Invalid data or column name")

        # Ensure we have valid geometries - compute centroids for non-point geometries
        gdf_copy = gdf.copy()
        gdf_copy = gdf_copy[gdf_copy.geometry.notna() & ~gdf_copy.geometry.is_empty]

        if gdf_copy.empty:
            raise ValueError("No valid geometries found for heatmap")

        # Get centroids for all geometry types
        gdf_copy['_centroid'] = gdf_copy.geometry.centroid
        gdf_copy['_heat_lat'] = gdf_copy._centroid.y
        gdf_copy['_heat_lon'] = gdf_copy._centroid.x

        # Ensure numeric column
        if not pd.api.types.is_numeric_dtype(gdf_copy[column]):
            raise ValueError(f"Column '{column}' must be numeric for heatmap")

        gdf_copy['_heat_val'] = pd.to_numeric(gdf_copy[column], errors='coerce').fillna(0)

        # Build valid data points
        valid_data = gdf_copy[['_heat_lat', '_heat_lon', '_heat_val']].dropna().values.tolist()

        if not valid_data:
            raise ValueError("No valid data points for heatmap")

        # ============================================
        # FIXED: Calculate center and bounds FIRST
        # ============================================
        lats = [p[0] for p in valid_data]
        lons = [p[1] for p in valid_data]
        avg_lat = sum(lats) / len(lats)
        avg_lon = sum(lons) / len(lons)
        
        # Auto-fit bounds with padding
        padding_deg = max((max(lats) - min(lats)), (max(lons) - min(lons))) * 0.1
        padding_deg = max(padding_deg, 0.01)  
        
        bounds = [[min(lats) - padding_deg, min(lons) - padding_deg],
                  [max(lats) + padding_deg, max(lons) + padding_deg]]

        # ============================================
        # NOW create the map with calculated center
        # ============================================
        m = folium.Map(
            location=[avg_lat, avg_lon],
            control_scale=True
        )

        # Auto-fit to data bounds
        m.fit_bounds(bounds)

        # Add heatmap with named layer
        HeatMap(
            valid_data,
            radius=20 if len(valid_data) > 500 else 15,
            blur=15,
            max_zoom=15,
            min_opacity=0.5,
            gradient={0.4: 'blue', 0.6: 'lime', 0.8: 'orange', 1: 'red'},
            name="DensityHeatmap"
        ).add_to(m)

        # Add interactive controls
        _add_heatmap_controls(m)
        return m._repr_html_()

    except Exception as e:
        error_html = f"""
        <div style="color:red; padding:20px; font-family:sans-serif">
            <h3>Heatmap Error</h3>
            <p>{str(e)}</p>
            <p>Try: 'check data quality' or 'use different column'</p>
        </div>
        """
        return error_html

def _add_heatmap_controls(map_obj):
    """Add interactive controls to heatmap"""
    controls = """
    <div id="heatmapControls" style="position:fixed; bottom:20px; left:20px; z-index:1000; background:white; padding:10px; border-radius:5px; box-shadow:0 0 10px rgba(0,0,0,0.3); width:300px;">
        <h4 style="margin-top:0;">Heatmap Controls</h4>

        <div class="control-group">
            <label>Opacity: <span id="heatOpacityValue">0.7</span></label>
            <input type="range" id="heatOpacitySlider" min="0" max="1" step="0.05" value="0.7" style="width:100%">
        </div>

        <div class="control-group">
            <label>Intensity: <span id="heatRadiusValue">15</span></label>
            <input type="range" id="heatRadiusSlider" min="5" max="30" step="1" value="15" style="width:100%">
        </div>
    </div>

    <script>
        // Opacity control
        document.getElementById('heatOpacitySlider').addEventListener('input', function(e) {
            document.getElementById('heatOpacityValue').textContent = e.target.value;
            map.eachLayer(function(layer) {
                if (layer.options && layer.options.name === 'DensityHeatmap') {
                    layer.setOptions({minOpacity: parseFloat(e.target.value)});
                }
            });
        });

        // Radius control
        document.getElementById('heatRadiusSlider').addEventListener('input', function(e) {
            document.getElementById('heatRadiusValue').textContent = e.target.value;
            map.eachLayer(function(layer) {
                if (layer.options && layer.options.name === 'DensityHeatmap') {
                    layer.setOptions({radius: parseInt(e.target.value)});
                }
            });
        });
    </script>
    """
    map_obj.get_root().html.add_child(folium.Element(controls))

def create_static_map(gdf, column, styles, user_message):
    # Default styles if not provided
    default_styles = {
        'legend_loc': 'lower right',
        'legend_size': 'small',
        'legend_markerscale': 0.5,
        'legend_handlelength': 1.0,
        'legend_labelspacing': 0.6,
        'legend_handletextpad': 0.3,
        'title_fontsize': 14,
        'legend_title_fontsize': 8,
        'color_scheme': 'YlGn',
        'classification_scheme': 'NaturalBreaks',
        'k_classes': 5,
        'north_arrow_position': 'top right',
        'grid': False,
        'scale_bar': True,
        'padding': 0.1,
        'title': f"{column} Distribution",
        'legend_title': column
    }

    # Extract title from user message if specified
    if "title" in user_message.lower():
        title_part = user_message.split("title")[1].strip()
        if len(title_part) > 0:
            default_styles['title'] = title_part.split(".")[0].strip()

    # Extract legend title from user message if specified
    if "legend title" in user_message.lower():
        legend_part = user_message.split("legend title")[1].strip()
        if len(legend_part) > 0:
            default_styles['legend_title'] = legend_part.split(".")[0].strip()

    # Merge user styles with defaults
    styles = {**default_styles, **styles}

    # Calculate the geographic extent of the data
    xmin, ymin, xmax, ymax = gdf.total_bounds
    width = xmax - xmin
    height = ymax - ymin

    # Handle zero-width or zero-height edge cases
    if width == 0:
        width = 0.01
    if height == 0:
        height = 0.01

    # Adjust figure size dynamically based on the extent
    aspect_ratio = width / height
    if aspect_ratio > 1:  
        fig_width = 10
        fig_height = 10 / aspect_ratio
    else:  # Taller than wide
        fig_height = 10
        fig_width = 10 * aspect_ratio

    fig, ax = plt.subplots(figsize=(max(fig_width, 6), max(fig_height, 6)))

    try:
        # Ensure column exists
        if column not in gdf.columns:
            raise ValueError(f"Column '{column}' not found in data")

        # Handle categorical/non-numeric data
        if gdf[column].dtype == 'object' or not pd.api.types.is_numeric_dtype(gdf[column]):
            unique_values = gdf[column].dropna().unique()
            num_categories = len(unique_values)

            if num_categories == 0:
                raise ValueError(f"No valid values in column '{column}'")

            # Use a colormap with enough distinct colors
            if num_categories > 20:
                cmap = plt.get_cmap('tab20', 20)
                # Cycle colors for more than 20 categories
                color_dict = {val: cmap(i % 20) for i, val in enumerate(unique_values)}
            elif num_categories > 10:
                cmap = plt.get_cmap('tab20', num_categories)
                color_dict = {val: cmap(i) for i, val in enumerate(unique_values)}
            else:
                cmap = plt.get_cmap('tab10', num_categories)
                color_dict = {val: cmap(i) for i, val in enumerate(unique_values)}

            # Plot each category with its assigned color
            for val, color in color_dict.items():
                subset = gdf[gdf[column] == val]
                if not subset.empty:
                    subset.plot(ax=ax, color=color, label=str(val))

            # Create legend
            legend_elements = [
                Patch(facecolor=color_dict[val], edgecolor='black', label=str(val)[:40])
                for val in unique_values
            ]

            # Limit legend entries to avoid overflow
            if len(legend_elements) > 20:
                legend_elements = legend_elements[:20]
                legend_elements.append(Patch(facecolor='gray', edgecolor='black', label='... (more)'))

            ax.legend(
                handles=legend_elements,
                title=styles['legend_title'],
                loc=styles['legend_loc'],
                fontsize=styles['legend_size'],
                title_fontsize=styles['legend_title_fontsize'],
                frameon=True,
                framealpha=0.8
            )

        else:  # Numeric data
            # Ensure numeric type and handle NaN values
            gdf[column] = pd.to_numeric(gdf[column], errors='coerce').fillna(0)

            # Check if we have variation in data
            if gdf[column].nunique() <= 1:
                # All same value - plot single color
                gdf.plot(ax=ax, color='#1f77b4', edgecolor='black', linewidth=0.5)
                ax.set_title(f"{styles['title']} (uniform value: {gdf[column].iloc[0]})",
                             fontsize=styles['title_fontsize'], pad=20)
            else:
                # Apply classification
                k = min(styles["k_classes"], gdf[column].nunique())
                if styles["classification_scheme"] == "NaturalBreaks":
                    classifier = mapclassify.NaturalBreaks(gdf[column], k=k)
                elif styles["classification_scheme"] == "EqualInterval":
                    classifier = mapclassify.EqualInterval(gdf[column], k=k)
                elif styles["classification_scheme"] == "Quantiles":
                    classifier = mapclassify.Quantiles(gdf[column], k=k)
                else:
                    classifier = mapclassify.NaturalBreaks(gdf[column], k=k)

                # Plot with classified values
                gdf.plot(
                    column=column,
                    cmap=styles["color_scheme"],
                    scheme=styles["classification_scheme"].lower(),
                    classification_kwds={"k": k},
                    legend=True,
                    legend_kwds={
                        "loc": styles['legend_loc'],
                        "title": styles['legend_title'],
                        "fmt": "{:.0f}",
                        "fontsize": styles['legend_size'],
                        "title_fontsize": styles['legend_title_fontsize'],
                        "frameon": True,
                        "framealpha": 0.8
                    },
                    ax=ax,
                    edgecolor='black',
                    linewidth=0.5
                )

                # Customize legend labels
                legend = ax.get_legend()
                if legend:
                    class_bins = classifier.bins
                    labels = []
                    for i in range(len(class_bins)):
                        if i == 0:
                            labels.append(f"< {class_bins[i]:.2f}")
                        else:
                            labels.append(f"{class_bins[i-1]:.2f} - {class_bins[i]:.2f}")

                    # Update legend labels
                    for text, new_label in zip(legend.get_texts(), labels):
                        text.set_text(new_label)

                    # Replace circular markers with rectangular patches
                    for handle in legend.legend_handles:
                        if hasattr(handle, 'set_marker'):
                            handle.set_marker("s")

        # Set title
        ax.set_title(styles['title'], fontsize=styles['title_fontsize'], pad=20)

        # Set geographic extent with padding
        padding = styles['padding']
        ax.set_xlim(xmin - padding * width, xmax + padding * width)
        ax.set_ylim(ymin - padding * height, ymax + padding * height)

        # Add north arrow
        _add_north_arrow(ax, position=styles['north_arrow_position'])

        # Add grid if enabled
        if styles['grid']:
            ax.grid(True, linestyle='--', alpha=0.5)

        if styles.get('scale_bar', False):
            _add_scale_bar(ax, xmin, ymin, width, height)

        # Save to buffer
        img = BytesIO()
        plt.savefig(img, format='png', bbox_inches='tight', dpi=150)
        plt.close(fig)
        img.seek(0)

        return f"data:image/png;base64,{base64.b64encode(img.read()).decode('utf-8')}"

    except Exception as e:
        plt.close(fig)
        raise ValueError(f"Error generating static map: {str(e)}")

def create_interactive_map(gdf, column, user_message):
    """
    Creates an interactive map with a choropleth layer and integrated layer controls.
    Handles both numeric and categorical data with appropriate visualization.
    """
    try:
        # Work on a copy
        gdf = gdf.copy()

        # Handle NaN values
        if column not in gdf.columns:
            raise ValueError(f"Column '{column}' not found in data")

        if gdf[column].isna().any():
            if gdf[column].dtype in ['float64', 'int64']:
                gdf[column] = gdf[column].fillna(0)
            else:
                gdf[column] = gdf[column].fillna('Unknown')

        # Calculate center - handle any geometry type
        gdf_projected = gdf.to_crs(epsg=3857)
        centroid = gdf_projected.geometry.centroid
        center_x = centroid.x.mean()
        center_y = centroid.y.mean()
        center_wgs84 = gpd.GeoSeries(
            [gpd.points_from_xy([center_x], [center_y])[0]],
            crs="EPSG:3857"
        ).to_crs(epsg=4326)
        center = [center_wgs84.y.iloc[0], center_wgs84.x.iloc[0]]

        # Create base map
        m = folium.Map(location=center, zoom_start=6, tiles=None)

        # Add basemap options
        folium.TileLayer(
            "OpenStreetMap",
            name="OpenStreetMap",
            attr="&copy; <a href='https://www.openstreetmap.org/copyright'>OpenStreetMap</a> contributors"
        ).add_to(m)
        folium.TileLayer(
            "CartoDB positron",
            name="CartoDB Positron",
            attr='&copy; <a href="http://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="http://cartodb.com/attributions">CartoDB</a>'
        ).add_to(m)
        folium.TileLayer(
            "CartoDB dark_matter",
            name="CartoDB Dark Matter",
            attr='&copy; <a href="http://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="http://cartodb.com/attributions">CartoDB</a>'
        ).add_to(m)

        # Determine if data is categorical or numeric
        is_categorical = gdf[column].dtype == 'object' or not pd.api.types.is_numeric_dtype(gdf[column])

        if is_categorical:
            # Categorical data visualization
            unique_values = gdf[column].dropna().unique()

            # Limit categories for visual clarity
            if len(unique_values) > 12:
                # Group less frequent values into "Other"
                value_counts = gdf[column].value_counts()
                top_values = set(value_counts.head(11).index.tolist())
                gdf[column] = gdf[column].apply(lambda x: x if x in top_values else 'Other')
                unique_values = gdf[column].unique()

            # Create color palette
            n_colors = len(unique_values)
            color_palette = [
                '#1f77b4', '#ff7f0e', '#2ca02c', '#d62728', '#9467bd',
                '#8c564b', '#e377c2', '#7f7f7f', '#bcbd22', '#17becf',
                '#aec7e8', '#ffbb78'
            ]

            color_map = {val: color_palette[i % len(color_palette)] for i, val in enumerate(unique_values)}

            def style_function(feature):
                val = feature['properties'].get(column, 'Unknown')
                return {
                    'fillColor': color_map.get(val, 'gray'),
                    'color': 'black',
                    'weight': 0.5,
                    'fillOpacity': 0.7
                }

            # Add GeoJson layer
            folium.GeoJson(
                gdf,
                style_function=style_function,
                tooltip=folium.GeoJsonTooltip(
                    fields=[col for col in gdf.columns if col != 'geometry' and not col.startswith('_')][:10],
                    aliases=[f"{col}:" for col in gdf.columns if col != 'geometry' and not col.startswith('_')][:10]
                ),
                name=column
            ).add_to(m)

            # Add legend for categorical data
            legend_items = ''.join([
                f'<div><i style="background:{color_map[val]};width:15px;height:15px;display:inline-block;margin-right:5px;"></i> {str(val)[:30]}</div>'
                for val in unique_values
            ])

            legend_html = f"""
            <div style="position: fixed;
                     bottom: 50px; right: 50px;
                     width: auto; min-width: 150px; height: auto;
                     background-color: white;
                     border:2px solid grey; z-index:9999;
                     padding: 10px;
                     font-size:12px;
                     overflow-y: auto;
                     max-height: 300px;
                     border-radius: 5px;">
             <p style="margin:0;font-weight:bold;margin-bottom:5px;">{column}</p>
             {legend_items}
            </div>
            """
            m.get_root().html.add_child(folium.Element(legend_html))

        else:
            # Numeric data visualization
            gdf[column] = pd.to_numeric(gdf[column], errors='coerce').fillna(0)

            if gdf[column].nunique() > 1:
                # Use GeoJson with style based on values instead of Choropleth
                
                vmin = gdf[column].min()
                vmax = gdf[column].max()

                # Create color scale
                colormap = cm.linear.YlGn_09.scale(vmin, vmax)

                def numeric_style_function(feature):
                    val = feature['properties'].get(column, 0)
                    try:
                        val = float(val) if val is not None else vmin
                    except (TypeError, ValueError):
                        val = vmin
                    return {
                        'fillColor': colormap(val),
                        'color': 'black',
                        'weight': 0.5,
                        'fillOpacity': 0.7
                    }

                # Add GeoJson layer with numeric styling
                folium.GeoJson(
                    gdf,
                    style_function=numeric_style_function,
                    tooltip=folium.GeoJsonTooltip(
                        fields=[col for col in gdf.columns if col != 'geometry' and not col.startswith('_')][:10],
                        aliases=[f"{col}:" for col in gdf.columns if col != 'geometry' and not col.startswith('_')][:10]
                    ),
                    name=column
                ).add_to(m)

                # Add color legend
                colormap.caption = column
                colormap.add_to(m)

            else:
                # Handle case where all values are the same
                folium.GeoJson(
                    gdf,
                    style_function=lambda x: {
                        'fillColor': '#1f77b4',
                        'color': 'black',
                        'weight': 0.5,
                        'fillOpacity': 0.7
                    },
                    tooltip=folium.GeoJsonTooltip(
                        fields=[col for col in gdf.columns if col != 'geometry' and not col.startswith('_')][:10],
                        aliases=[f"{col}:" for col in gdf.columns if col != 'geometry' and not col.startswith('_')][:10]
                    ),
                    name=column
                ).add_to(m)

        # Add map controls
        Fullscreen().add_to(m)
        folium.LayerControl(position="topright").add_to(m)
        MeasureControl(primary_length_unit='kilometers', position="bottomleft").add_to(m)
        Draw(position="bottomright").add_to(m)

        # Add title if specified in user message
        if "title" in user_message.lower():
            title_part = user_message.split("title")[1].strip()
            if len(title_part) > 0:
                title = title_part.split(".")[0].strip()
                title_html = f'''
                <h3 style="position: fixed;
                           top: 10px; left: 50%;
                           transform: translateX(-50%);
                           background-color: white;
                           padding: 5px 15px;
                           border-radius: 5px;
                           border: 1px solid grey;
                           z-index: 9999;
                           font-family: Arial, sans-serif;">
                    {title}
                </h3>
                '''
                m.get_root().html.add_child(folium.Element(title_html))

        return m._repr_html_()

    except Exception as e:
        raise ValueError(f"Error creating interactive map: {str(e)}")

def _add_scale_bar(ax, xmin, ymin, width, height):
    """Add a scale bar to matplotlib plot"""
    center_lat = ymin + height / 2

    # Approximate length of 1 degree at the center latitude (in km)
    lon_degree_km = 111.320 * np.cos(np.deg2rad(center_lat))
    lat_degree_km = 110.574

    if lon_degree_km <= 0:
        lon_degree_km = lat_degree_km

    # Determine a reasonable scale bar length based on data extent
    extent_km = max(width * lon_degree_km, height * lat_degree_km)
    if extent_km <= 0:
        extent_km = 1

    # Round to nice number
    target_length_km = 10 ** np.floor(np.log10(extent_km / 3))
    if extent_km / target_length_km > 15:
        target_length_km *= 5
    elif extent_km / target_length_km > 7:
        target_length_km *= 2

    scale_bar_length_degrees = target_length_km / lon_degree_km

    # Position at bottom center
    scale_bar_position_x = xmin + width / 2 - scale_bar_length_degrees / 2
    scale_bar_position_y = ymin + height * 0.02

    ax.plot([scale_bar_position_x, scale_bar_position_x + scale_bar_length_degrees],
            [scale_bar_position_y, scale_bar_position_y],
            color='black', linewidth=3)

    ax.text(scale_bar_position_x + scale_bar_length_degrees / 2, scale_bar_position_y - height * 0.02,
            f"{int(target_length_km)} km", ha='center', va='top', fontsize=10)

    ax.text(scale_bar_position_x, scale_bar_position_y - height * 0.04,
            "0", ha='right', va='top', fontsize=8)
    ax.text(scale_bar_position_x + scale_bar_length_degrees, scale_bar_position_y - height * 0.04,
            f"{int(target_length_km)}", ha='left', va='top', fontsize=8)

def _add_north_arrow(ax, position='top right'):
    """Add a professional-looking north arrow to matplotlib plot"""
    arrow_style = dict(
        facecolor='black',
        edgecolor='black',
        arrowstyle='->,head_width=0.4,head_length=0.6',
        linewidth=1,
        shrinkA=0,
        shrinkB=0
    )

    if position == 'top right':
        x, y = 0.95, 0.95
        xytext = (x, y-0.05)
    elif position == 'top left':
        x, y = 0.05, 0.95
        xytext = (x, y-0.05)
    elif position == 'bottom right':
        x, y = 0.95, 0.05
        xytext = (x, y+0.05)
    elif position == 'bottom left':
        x, y = 0.05, 0.05
        xytext = (x, y+0.05)
    else:  # default to top right
        x, y = 0.95, 0.95
        xytext = (x, y-0.05)

    ax.annotate(
        'N',
        xy=(x, y),
        xytext=xytext,
        arrowprops=arrow_style,
        ha='center',
        va='center',
        fontsize=12,
        xycoords='axes fraction',
        bbox=dict(boxstyle='round,pad=0.2', facecolor='white', edgecolor='black', alpha=0.8)
    )

def parse_style_instructions(message):
    """Parse user message for style instructions"""
    styles = {
        "legend_loc": "lower left",
        'legend_size': 'small',
        'legend_markerscale': 0.5,
        'legend_handlelength': 1.0,
        'legend_labelspacing': 0.6,
        'legend_handletextpad': 0.3,
        "north_arrow_position": "top right",
        "color_scheme": "YlGn",
        "grid": False,
        "scale_bar": True,
    }

    # Legend position parsing
    if "legend to left" in message.lower():
        styles["legend_loc"] = "upper left"
    elif "legend to right" in message.lower():
        styles["legend_loc"] = "upper right"
    elif "legend to bottom left" in message.lower():
        styles["legend_loc"] = "lower left"
    elif "legend to bottom right" in message.lower():
        styles["legend_loc"] = "lower right"

    # Legend size parsing
    if "legend size small" in message.lower():
        styles["legend_size"] = "small"
    elif "legend size large" in message.lower():
        styles["legend_size"] = "large"

    # North arrow position parsing
    if "north arrow to top left" in message.lower():
        styles["north_arrow_position"] = "top left"
    elif "north arrow to bottom right" in message.lower():
        styles["north_arrow_position"] = "bottom right"
    elif "north arrow to bottom left" in message.lower():
        styles["north_arrow_position"] = "bottom left"
    elif "north arrow to top right" in message.lower():
        styles["north_arrow_position"] = "top right"

    # Color scheme parsing
    color_mapping = {
        "blues": "Blues",
        "reds": "Reds",
        "greens": "Greens",
        "purples": "Purples",
        "ylgn": "YlGn",
    }
    for key, value in color_mapping.items():
        if f"color scheme {key}" in message.lower():
            styles["color_scheme"] = value
            break

    # Grid and scale bar parsing
    if "show grid" in message.lower():
        styles["grid"] = True
    if "hide scale bar" in message.lower():
        styles["scale_bar"] = False

    return styles
