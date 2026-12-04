"""ScoutAI – startup scouting workspace. Run with: streamlit run app.py"""
from pathlib import Path

import streamlit as st

from scoutai.providers import public_demo
from ui import common

common.load_dotenv(Path(__file__).with_name(".env"))

st.set_page_config(page_title="ScoutAI", page_icon="🔭", layout="wide")
st.markdown(common.CSS, unsafe_allow_html=True)

from ui import collections_page, companies, compare_page, data_page, home, profile, settings_page  # noqa: E402

common.PAGES.update({
    "home": st.Page(home.render, title="Today", icon=":material/today:", url_path="today", default=True),
    "companies": st.Page(companies.render, title="Companies", icon=":material/apartment:", url_path="companies"),
    "profile": st.Page(profile.render, title="Profile", icon=":material/badge:", url_path="profile"),
    "collections": st.Page(collections_page.render, title="Collections", icon=":material/folder_special:",
                           url_path="collections"),
    "compare": st.Page(compare_page.render, title="Compare", icon=":material/compare_arrows:", url_path="compare"),
    "data": st.Page(data_page.render, title="Import / Export", icon=":material/swap_vert:", url_path="data"),
    "settings": st.Page(settings_page.render, title="Settings", icon=":material/tune:", url_path="settings"),
})

nav = st.navigation({
    "Scouting": [common.PAGES[k] for k in ("home", "companies", "profile", "collections", "compare")],
    "Workspace": [common.PAGES["data"], common.PAGES["settings"]],
})
ASSETS = Path(__file__).with_name("assets")
st.logo(str(ASSETS / "logo.svg"), icon_image=str(ASSETS / "mark.svg"), size="large")
if public_demo():
    st.sidebar.info("Public demo with fictional companies. AI features run offline and return sample data. "
                    "Other visitors see your changes, and the data resets when the app restarts.",
                    icon=":material/science:")
common.get_conn()
common.show_flash()
nav.run()
