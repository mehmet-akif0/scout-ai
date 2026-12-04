"""Runs one ScoutAI page under Streamlit's AppTest (selected by SCOUTAI_TEST_PAGE)."""
import os

import streamlit as st

from ui import common
from ui import collections_page, companies, compare_page, data_page, home, profile, settings_page

renders = {"home": home.render, "companies": companies.render, "profile": profile.render,
           "collections": collections_page.render, "compare": compare_page.render, "data": data_page.render,
           "settings": settings_page.render}
common.PAGES.update({k: st.Page(f, title=k, url_path=k, default=(k == "home")) for k, f in renders.items()})
st.navigation(list(common.PAGES.values()), position="hidden")
common.get_conn()
common.show_flash()
renders[os.environ["SCOUTAI_TEST_PAGE"]]()
