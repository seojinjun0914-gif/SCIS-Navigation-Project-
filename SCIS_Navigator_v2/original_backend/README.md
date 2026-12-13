# Optional adapter for the original SCIS project

For self-contained Python, the standalone HTML file, or independent Streamlit hosting, use the parent folder. This adapter is only for a maintainer with the original **nav.py**, **school_data_detailed.json**, dependencies and server configuration.

1. In a test copy of the [original project](https://github.com/danielpikachu/SCIS-3D-Dynamic-Navigation), copy **navigator.py**, **scis_bridge.py** and the entire **scis_ui/** folder beside **nav.py**. The adapter contains its own UI copy. Its small **scis_ui/campus.js** enables the Python component and must be kept in that mode.
2. Use the original Python environment. Run `python -m streamlit run navigator.py`. Configure any credentials using your existing server-side settings. A configured Google service account can update the existing visit counter once per session. Test with a nonproduction counter if you need to avoid counting visits.
3. The original **navigate** function supplies the route and the A–C closure check. The adapter uses the original JSON data on each run. Test both the closed and open walkway states and verify the configured crowd service before replacing the entry point on a server.
4. To keep edits made to the independent version, copy its new website JS, HTML, CSS and assets into **scis_ui/**, excluding **campus.js**. Return to **nav.py** to restore the old UI. No live data or credentials are bundled here.
