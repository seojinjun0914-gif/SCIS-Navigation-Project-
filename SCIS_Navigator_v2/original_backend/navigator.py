"""Alternate Streamlit entry point for the SCIS campus app. Place beside nav.py."""
from pathlib import Path
import json
import runpy

import streamlit as st
from streamlit.components.v1 import declare_component
from scis_bridge import build_model, route_request

ROOT = Path(__file__).resolve().parent

def main():
    # Run only the original module's definitions and page config. Its __main__ stays off.
    api = runpy.run_path(str(ROOT / "nav.py"), run_name="scis_backend")
    api["init_language"]()
    school = json.loads((ROOT / "school_data_detailed.json").read_text(encoding="utf-8"))
    graph = api["build_navigation_graph"](school)
    model = build_model(graph, school)
    state = st.session_state

    # Keep credentials on the Python side. Only count entry to the map once per session.
    if "_scis_logged" not in state:
        state["_scis_logged"] = True
        state["_scis_visits"] = None
        try:
            if "google_service_account" in st.secrets:
                sheet = api["init_google_sheet"]()
                if sheet is not None:
                    state["_scis_visits"] = api["update_access_count"](sheet) or None
        except Exception:
            pass  # A missing optional counter never blocks navigation.

    st.markdown("""
        <style>
        [data-testid="stMainBlockContainer"],.block-container {
          max-width:100% !important; padding:3.75rem 0 0 !important;
        }
        [data-testid="stVerticalBlock"] {gap:0!important}
        iframe[title$="scis_navigator"] {
          width:100%; height:calc(100vh - 3.75rem) !important;
          height:calc(100dvh - 3.75rem) !important; border:0; display:block;
        }
        </style>
    """, unsafe_allow_html=True)
    widget = declare_component("scis_navigator", path=str(ROOT / "scis_ui"))
    answer = state.get("_scis_answer")
    request = widget(campus=model, response=answer, visits=state.get("_scis_visits"),
                     key="scis_navigator_v1", default=None)
    if not isinstance(request, dict):
        return
    uid = request.get("id")
    if not isinstance(uid, str) or len(uid)>80 or not uid or (answer and answer.get("id")==uid):
        return
    state["_scis_answer"] = route_request(api, graph, model, state, request)
    if hasattr(st,"rerun"):
        st.rerun()
    else:
        st.experimental_rerun()

if __name__ == "__main__":
    main()
