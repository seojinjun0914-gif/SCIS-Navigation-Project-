"""Optional independent Streamlit entry point. The desktop version just needs run.py."""
import streamlit as st
from streamlit.components.v1 import html

from run import ROOT, single_page
from routing import load_map, route_script

st.set_page_config(page_title="SCIS Campus Navigator", page_icon="🧭", layout="wide")


@st.cache_data(show_spinner=False)
def make_page(version):
    return single_page(route_script(load_map()))


# Invalidate the cached page after edits, even in an existing Streamlit session.
files = [ROOT / "campus.json", ROOT / "routing.py", ROOT / "run.py"]
files.extend(p for p in (ROOT / "website").rglob("*") if p.is_file())
revision = tuple((p.name, p.stat().st_mtime_ns) for p in sorted(files))
st.markdown("""
<style>
[data-testid="stMainBlockContainer"],.block-container {
  padding:3.6rem 0 0 !important;max-width:100% !important;
}
[data-testid="stVerticalBlock"] {gap:0!important}
iframe[srcdoc] {
  display:block;border:none;width:100%;
  height:calc(100vh - 3.6rem) !important;height:calc(100dvh - 3.6rem) !important;
}
</style>
""", unsafe_allow_html=True)
html(make_page(revision), height=850, scrolling=False)
