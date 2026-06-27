import rasterio
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.colors import LogNorm, PowerNorm
from io import BytesIO
import base64

def calculate_index(raster_path, index_type, bands):
    with rasterio.open(raster_path) as src:
        band_data = {band: src.read(band) for band in bands}

        if index_type == 'NDVI':
            nir, red = band_data[bands[0]], band_data[bands[1]]
            ndvi = (nir.astype(float) - red.astype(float)) / (nir + red + 1e-10)
            return ndvi

        elif index_type == 'NDWI':
            green, nir = band_data[bands[0]], band_data[bands[1]]
            ndwi = (green.astype(float) - nir.astype(float)) / (green + nir + 1e-10)
            return ndwi

        elif index_type == 'SAWI':
            nir, swir = band_data[bands[0]], band_data[bands[1]]
            sawi = (nir.astype(float) - swir.astype(float)) / (nir + swir + 1e-10)
            return sawi

def create_raster_visualization(index_data, index_type):
    fig, ax = plt.subplots(figsize=(10, 8))

    if index_type == 'NDVI':
        cmap = 'YlGn'
        vmin, vmax = -1, 1
    elif index_type == 'NDWI':
        cmap = 'Blues'
        vmin, vmax = -1, 1
    else:  # SAWI
        cmap = 'RdYlBu'
        vmin, vmax = -1, 1

    img = ax.imshow(index_data, cmap=cmap, vmin=vmin, vmax=vmax)
    plt.colorbar(img, ax=ax, label=index_type)
    ax.set_title(f'{index_type} Visualization')
    ax.axis('off')

    buf = BytesIO()
    plt.savefig(buf, format='png', bbox_inches='tight', dpi=100)
    plt.close()
    buf.seek(0)

    return f"data:image/png;base64,{base64.b64encode(buf.read()).decode('utf-8')}"


def visualize_single_band_raster(raster_path, colormap='viridis', title=None):
    """
    Visualize a single-band raster (e.g., population, elevation, temperature).
    Automatically handles:
    - NoData values
    - Log scaling for skewed data (like population)
    - Geographic bounds from raster metadata
    - Proper color scaling
    """
    with rasterio.open(raster_path) as src:
        data = src.read(1)
        nodata = src.nodata
        bounds = src.bounds
        crs = src.crs

        # Mask NoData values
        if nodata is not None:
            data = np.where(data == nodata, np.nan, data)

        # Also mask common NoData values
        data = np.where((data == -9999) | (data == -32768) | (data == 0) | (data < -1e10), np.nan, data)

        # Get valid data for statistics
        valid_data = data[~np.isnan(data)]

        if len(valid_data) == 0:
            raise ValueError("No valid data found in raster")

        vmin = np.percentile(valid_data, 2)
        vmax = np.percentile(valid_data, 98)

        # Determine if data is skewed (like population)
        skewness = np.mean((valid_data - np.median(valid_data))**3) / (np.std(valid_data)**3 + 1e-10)

        fig, ax = plt.subplots(figsize=(12, 10))

        # Use log scale for highly skewed data (population, etc.)
        if skewness > 2 and vmin > 0:
            vmin_log = max(vmin, valid_data[valid_data > 0].min() if np.any(valid_data > 0) else 1)
            img = ax.imshow(data, cmap=colormap, norm=LogNorm(vmin=vmin_log, vmax=vmax))
            scale_text = " (Log Scale)"
        else:
            img = ax.imshow(data, cmap=colormap, vmin=vmin, vmax=vmax)
            scale_text = ""

        # Add colorbar
        cbar = plt.colorbar(img, ax=ax, shrink=0.6, pad=0.02)
        cbar.set_label('Value', rotation=270, labelpad=20, fontsize=11)

        # Set title
        if title:
            ax.set_title(f'{title}{scale_text}', fontsize=14, fontweight='bold', pad=15)
        else:
            ax.set_title(f'Raster Visualization{scale_text}', fontsize=14, fontweight='bold', pad=15)

        # Add geographic info
        if bounds:
            ax.set_xlabel(f'Longitude: {bounds.left:.2f} to {bounds.right:.2f}', fontsize=9)
            ax.set_ylabel(f'Latitude: {bounds.bottom:.2f} to {bounds.top:.2f}', fontsize=9)

        ax.axis('off')

        # Add statistics text
        stats_text = f"Min: {np.nanmin(valid_data):.2f} | Max: {np.nanmax(valid_data):.2f}\n"
        stats_text += f"Mean: {np.nanmean(valid_data):.2f} | Median: {np.nanmedian(valid_data):.2f}"
        ax.text(0.02, 0.98, stats_text, transform=ax.transAxes, fontsize=9,
                verticalalignment='top', bbox=dict(boxstyle='round', facecolor='white', alpha=0.8))

        plt.tight_layout()

        buf = BytesIO()
        plt.savefig(buf, format='png', bbox_inches='tight', dpi=150, 
                    facecolor='white', edgecolor='none')
        plt.close(fig)
        buf.seek(0)

        return f"data:image/png;base64,{base64.b64encode(buf.read()).decode('utf-8')}"
