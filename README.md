 MapChatterBot

**An AI‑powered web application that lets you chat with geospatial data.**

- Upload **vector** data (GeoJSON, CSV, Shapefile) or **raster** data (single‑band or multi‑band GeoTIFF). 
- The AI assistant can:
  - Generate choropleth maps from vector layers.
  - Visualize single‑band rasters automatically.
  - **Calculate vegetation, water and soil indices** (NDVI, NDWI, SAWI) on multi‑band rasters.
- Built with **Flask**, **Flask‑Login**, **Flask‑CORS**, **Geopandas**, **Rasterio**, **Matplotlib** and **Google Generative AI** for natural‑language processing.
- Modern, responsive UI with drag‑and‑drop uploads and dynamic band‑selection dialogs.

 Quick Start

```bash
 Clone the repo
https://github.com/Furqan303/MapChatterBot/
cd MapChatterBot/AI-Powered-mapping-webApp

 Create a virtual environment (Windows example)
python -m venv env
env\Scripts\activate

 Install dependencies
pip install -r requirements.txt

 Set environment variables (create a .env file)
 SECRET_KEY, DATABASE_URL, GENAI_API_KEY, etc. 

echo "SECRET_KEY=your-secret-key" > .env

echo "GENAI_API_KEY=your-gemini-api-key" >> .env

It also run through opensource model depending on your choice.

 Run the app
flask run  # or `python run.py`
```

The app will be available at `http://127.0.0.1:5000/`. Sign up / log in, then start chatting about your data!

 Upload Guide

- **Vector formats**: `.geojson`, `.json`, `.csv` (with lat/lon or WKT geometry), zipped Shapefile.
- **Raster formats**: `.tif` / `.tiff`. Single‑band rasters are visualized automatically. Multi‑band rasters can be used for NDVI, NDWI, SAWI calculations.
- **Maximum file size**: 16 MB (configurable via `MAX_CONTENT_LENGTH`).

 Index Calculation (NDVI, NDWI, SAWI)

When you upload a multi‑band raster the app will prompt you to select the appropriate band numbers. The default mappings are:

| Index | Recommended Bands |
|-------|-------------------|
| **NDVI** | NIR = **4**, Red = **3** (for 4‑band images) or NIR = **5**, Red = **4** (Landsat 8/9) |
| **NDWI** | Green = **2**, NIR = **4** |
| **SAWI** | NIR = **4**, SWIR = **5** |

You can manually edit the numbers in the modal if your dataset uses a different ordering (e.g., Sentinel‑2).

 Project Structure

```
AI-Powered-mapping-webApp/
├─ app/
│  ├─ __init__.py           # Flask app factory
│  ├─ routes.py             # API endpoints & chat logic
│  ├─ utils/                # AI handler, raster processing, map generation
│  ├─ templates/            # Jinja HTML templates
│  └─ static/               # CSS, JS, images
├─ env/                     # Virtual environment (optional)
├─ requirements.txt         # Python dependencies
├─ config.py                # Flask configuration (secret, upload folder, limits)
└─ run.py                   # Entry point for development server
```

 Contributing

1. Fork the repository.
2. Create a feature branch.
3. Make your changes and ensure the app still runs (`flask run`).
4. Submit a pull request.

 License

This project is licensed under the MIT License.
