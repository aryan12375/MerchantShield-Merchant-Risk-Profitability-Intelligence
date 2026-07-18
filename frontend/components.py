"""Visual primitives for the MerchantShield Streamlit application."""

from __future__ import annotations

import html
from collections.abc import Iterable
from typing import Any

import streamlit as st

NAVY = "#0B315E"
DEEP_NAVY = "#071E3D"
TEAL = "#11A88A"
ORANGE = "#FF7A32"
RED = "#EF4B4B"
INK = "#14213D"
MUTED = "#64748B"
BORDER = "#E5EAF0"
CANVAS = "#F5F7FA"
WHITE = "#FFFFFF"

CHART_CONFIG = {
    "displayModeBar": False,
    "responsive": True,
    "scrollZoom": False,
}


def inject_theme() -> None:
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@600;700;800&display=swap');

        :root {
            --ms-navy: #0B315E;
            --ms-deep: #071E3D;
            --ms-teal: #11A88A;
            --ms-orange: #FF7A32;
            --ms-red: #EF4B4B;
            --ms-ink: #14213D;
            --ms-muted: #64748B;
            --ms-border: #E5EAF0;
            --ms-canvas: #F5F7FA;
            --ms-white: #FFFFFF;
        }

        *, *::before, *::after { box-sizing: border-box; }
        html, body { max-width: 100%; overflow-x: hidden; }
        [data-testid="stHorizontalBlock"] > [data-testid="column"] { min-width: 0; }
        [data-testid="stHorizontalBlock"], [data-testid="stVerticalBlock"], .element-container { max-width: 100%; }
        svg, canvas, img { max-width: 100%; }

        html, body, [class*="css"], [data-testid="stAppViewContainer"] {
            font-family: 'DM Sans', 'Segoe UI', sans-serif;
            color: var(--ms-ink);
        }
        [data-testid="stAppViewContainer"] {
            background:
                radial-gradient(circle at 84% -8%, rgba(17,168,138,.055), transparent 26rem),
                var(--ms-canvas);
        }
        [data-testid="stHeader"], #MainMenu, footer { display: none !important; }
        [data-testid="stToolbar"] { right: 1rem; }
        .stApp > header { background: transparent; }

        .block-container {
            max-width: 1640px;
            padding: 1.05rem 1.35rem 2.5rem 1.35rem;
        }
        section[data-testid="stSidebar"] {
            width: 272px !important;
            min-width: 272px !important;
            background: #fff;
            border-right: 1px solid var(--ms-border);
            box-shadow: 7px 0 30px rgba(14, 38, 66, .025);
        }
        section[data-testid="stSidebar"] > div { padding: 0 !important; }
        section[data-testid="stSidebar"] [data-testid="stSidebarContent"] {
            padding: 1.25rem 1.05rem .9rem;
            display: flex;
            flex-direction: column;
        }
        section[data-testid="stSidebar"] hr {
            margin: .65rem 0;
            border-color: var(--ms-border);
        }

        .ms-brand {
            display: flex;
            gap: .72rem;
            align-items: center;
            padding: .45rem .25rem .1rem;
        }
        .ms-brand__mark {
            width: 40px;
            height: 40px;
            border-radius: 12px;
            display: grid;
            place-items: center;
            background: linear-gradient(145deg, #0D3C71 0%, #061E3D 100%);
            color: white;
            box-shadow: 0 7px 18px rgba(11,49,94,.19);
        }
        .ms-brand__name {
            font-family: 'Manrope', sans-serif;
            font-weight: 800;
            font-size: 1.17rem;
            letter-spacing: -.035em;
            color: var(--ms-deep);
            white-space: nowrap;
        }
        .ms-brand__tag {
            margin: .3rem .25rem 1.05rem;
            color: var(--ms-muted);
            font-size: .69rem;
            letter-spacing: .01em;
        }

        section[data-testid="stSidebar"] [data-testid="stRadio"] > label { display: none; }
        section[data-testid="stSidebar"] [role="radiogroup"] { gap: .16rem; }
        section[data-testid="stSidebar"] [role="radiogroup"] label {
            min-height: 42px;
            padding: .56rem .68rem;
            border-radius: 8px;
            color: #3F4D61;
            font-size: .88rem;
            font-weight: 600;
            transition: all .16s ease;
            cursor: pointer;
        }
        section[data-testid="stSidebar"] [role="radiogroup"] label:hover {
            color: var(--ms-navy);
            background: #F0F5FA;
        }
        section[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {
            color: #fff !important;
            background: linear-gradient(90deg, #073261 0%, #0B3A70 100%);
            box-shadow: 0 7px 16px rgba(11,49,94,.16);
        }
        section[data-testid="stSidebar"] [role="radiogroup"] [data-baseweb="radio"] > div:first-child,
        section[data-testid="stSidebar"] [role="radiogroup"] label > div:has(input[type="radio"]),
        section[data-testid="stSidebar"] [role="radiogroup"] input[type="radio"] { display: none !important; }
        section[data-testid="stSidebar"] [data-testid="stRadioOption"] > div > div > div:first-child {
            display: none !important;
        }
        section[data-testid="stSidebar"] [data-testid="stRadioOption"] > div > div { gap: 0 !important; }
        section[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) p,
        section[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) span { color: #fff !important; }
        section[data-testid="stSidebar"] [role="radiogroup"] label p { font-size: .88rem; }

        .ms-sidebar-spacer { height: .45rem; }
        .ms-data-status {
            border: 1px solid var(--ms-border);
            background: linear-gradient(150deg, #FFFFFF, #FAFCFE);
            border-radius: 10px;
            padding: .9rem;
            margin: .85rem 0 .55rem;
            box-shadow: 0 4px 13px rgba(14,38,66,.03);
        }
        .ms-data-status__title { font-size: .72rem; color: var(--ms-muted); font-weight: 700; text-transform: uppercase; letter-spacing: .055em; }
        .ms-data-status__line { display: flex; gap: .45rem; align-items: center; margin: .6rem 0 .45rem; font-size: .76rem; font-weight: 700; }
        .ms-live-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--ms-teal); box-shadow: 0 0 0 4px rgba(17,168,138,.09); }
        .ms-live-dot.demo { background: var(--ms-orange); box-shadow: 0 0 0 4px rgba(255,122,50,.09); }
        .ms-data-status__meta { font-size: .69rem; color: var(--ms-muted); line-height: 1.45; }
        .ms-account {
            display: flex; align-items: center; gap: .65rem;
            border-top: 1px solid var(--ms-border); padding: .85rem .2rem .1rem;
        }
        .ms-avatar { width: 35px; height: 35px; display: grid; place-items: center; border-radius: 50%; background: var(--ms-navy); color: white; font-size: .72rem; font-weight: 800; }
        .ms-account__name { font-size: .78rem; font-weight: 700; color: var(--ms-ink); }
        .ms-account__plan { font-size: .67rem; color: var(--ms-muted); margin-top: .08rem; }

        .ms-top-rule { height: 1px; background: var(--ms-border); margin: .78rem -1.35rem 1rem; }
        .ms-eyebrow {
            color: var(--ms-teal); text-transform: uppercase; letter-spacing: .09em;
            font-weight: 800; font-size: .66rem; margin-bottom: .32rem;
        }
        .ms-page-title {
            font-family: 'Manrope', sans-serif; color: var(--ms-deep);
            margin: 0; font-size: 1.55rem; line-height: 1.2; letter-spacing: -.035em;
        }
        .ms-page-subtitle { color: var(--ms-muted); font-size: .8rem; margin: .34rem 0 .95rem; }

        div[data-testid="stHorizontalBlock"] { gap: .75rem; }
        div[data-testid="stVerticalBlock"] { gap: .65rem; }
        .ms-card, .ms-metric, .ms-workflow, .ms-list-card, .ms-action-card {
            background: #fff;
            border: 1px solid var(--ms-border);
            border-radius: 10px;
            box-shadow: 0 5px 16px rgba(18, 45, 73, .045);
        }
        .ms-card { padding: .92rem 1rem; }
        .ms-card--flush { padding: 0; overflow: hidden; }
        .ms-card__head {
            display: flex; align-items: center; justify-content: space-between;
            gap: 1rem; margin-bottom: .58rem;
        }
        .ms-card__title { color: #233B5B; font-size: .79rem; font-weight: 800; }
        .ms-card__action { color: #2084CF; font-size: .68rem; font-weight: 700; white-space: nowrap; }
        .ms-card__subtitle { color: var(--ms-muted); font-size: .7rem; margin-top: .14rem; }

        .ms-metric {
            min-height: 112px; padding: .82rem .9rem .72rem;
            position: relative; overflow: hidden;
        }
        .ms-metric:after {
            content: ''; position: absolute; top: -24px; right: -30px;
            width: 90px; height: 90px; border-radius: 50%;
            background: radial-gradient(circle, rgba(17,168,138,.045), transparent 70%);
        }
        .ms-metric__label { font-size: .71rem; color: #34445B; font-weight: 700; display:flex; align-items:center; gap:.3rem; }
        .ms-info { width: 12px; height: 12px; border:1px solid #B7C0CC; color:#8B98A9; border-radius:50%; display:inline-grid; place-items:center; font-size:8px; font-weight:800; }
        .ms-metric__body { display:flex; align-items:flex-end; justify-content:space-between; margin-top:.52rem; gap:.4rem; }
        .ms-metric__value { color: #111D32; font-family:'Manrope',sans-serif; font-size:1.38rem; font-weight:800; letter-spacing:-.04em; line-height:1; }
        .ms-metric__spark { width: 64px; height: 27px; flex:0 0 64px; }
        .ms-metric__foot { display:flex; align-items:center; gap:.32rem; color:var(--ms-muted); font-size:.64rem; margin-top:.5rem; white-space:nowrap; }
        .ms-positive { color: var(--ms-teal); font-weight: 800; }
        .ms-negative { color: var(--ms-red); font-weight: 800; }
        .ms-warning { color: var(--ms-orange); font-weight: 800; }
        .ms-neutral { color: var(--ms-muted); font-weight: 800; }

        .ms-workflow { padding: .75rem .8rem; margin-bottom: .8rem; }
        .ms-flow {
            display: grid; grid-template-columns: 1.25fr 28px 1fr 28px 1fr 28px 1.1fr;
            align-items: center; gap: .3rem;
        }
        .ms-flow__item { display:flex; align-items:center; gap:.58rem; min-width:0; padding:.2rem; }
        .ms-flow__item:first-child { border:1px solid var(--ms-border); border-radius:8px; padding:.55rem .68rem; background:#FBFCFE; }
        .ms-flow__icon { width:36px; height:36px; flex:0 0 36px; border-radius:50%; display:grid; place-items:center; color:var(--ms-navy); background:#E9F7F4; font-size:1rem; font-weight:800; }
        .ms-flow__item:first-child .ms-flow__icon { background:var(--ms-navy); color:white; }
        .ms-flow__title { font-size:.7rem; color:var(--ms-ink); font-weight:800; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
        .ms-flow__copy { font-size:.61rem; color:var(--ms-muted); line-height:1.32; margin-top:.08rem; }
        .ms-flow__arrow { text-align:center; color:#C7CFD9; font-size:1.35rem; font-weight:300; }

        .ms-issue-row, .ms-rec-row {
            display:grid; align-items:center; border-top:1px solid #EDF0F4; padding:.64rem 0; gap:.62rem;
        }
        .ms-issue-row:first-of-type, .ms-rec-row:first-of-type { border-top:0; }
        .ms-issue-row { grid-template-columns: 30px 1fr auto; }
        .ms-rec-row { grid-template-columns: 31px minmax(170px, .9fr) minmax(210px, 1.45fr) auto; }
        .ms-row-icon { width:29px; height:29px; display:grid; place-items:center; border-radius:8px; font-size:.8rem; font-weight:800; }
        .ms-row-icon.teal { color:var(--ms-teal); background:#E9F8F4; }
        .ms-row-icon.orange { color:var(--ms-orange); background:#FFF2E9; }
        .ms-row-icon.red { color:var(--ms-red); background:#FFF0F0; }
        .ms-row-icon.blue { color:#2D77BA; background:#EAF3FB; }
        .ms-row-title { color:#233B5B; font-size:.69rem; font-weight:800; }
        .ms-row-copy { color:var(--ms-muted); font-size:.62rem; margin-top:.13rem; line-height:1.35; }
        .ms-row-value { color:#183452; font-size:.7rem; font-weight:800; text-align:right; white-space:nowrap; }
        .ms-impact { color:var(--ms-teal); font-size:.73rem; font-weight:800; text-align:right; white-space:nowrap; }

        .ms-badge { display:inline-flex; align-items:center; border-radius:999px; padding:.22rem .47rem; font-size:.6rem; font-weight:800; line-height:1; }
        .ms-badge.teal, .ms-badge.healthy, .ms-badge.ready, .ms-badge.paid { color:#07856E; background:#E6F8F3; }
        .ms-badge.orange, .ms-badge.medium, .ms-badge.review, .ms-badge.processing { color:#D96423; background:#FFF1E8; }
        .ms-badge.red, .ms-badge.high, .ms-badge.critical, .ms-badge.delayed, .ms-badge.exception { color:#D53B3B; background:#FFF0F0; }
        .ms-badge.blue, .ms-badge.new { color:#256CA6; background:#EAF3FB; }
        .ms-badge.gray, .ms-badge.planned { color:#5D6A7B; background:#EFF2F5; }

        .ms-statline { display:flex; gap:.55rem; align-items:center; padding:.48rem 0; border-top:1px solid #EEF1F4; }
        .ms-statline:first-child { border-top:0; }
        .ms-statline__label { color:var(--ms-muted); font-size:.67rem; flex:1; }
        .ms-statline__value { color:var(--ms-ink); font-size:.68rem; font-weight:800; }

        .ms-donut {
            --score: 68; --color: var(--ms-orange);
            width: 112px; height:112px; border-radius:50%;
            background: conic-gradient(var(--color) calc(var(--score) * 1%), #EDF1F5 0);
            display:grid; place-items:center; position:relative; margin:.35rem auto .45rem;
        }
        .ms-donut:after { content:''; width:84px; height:84px; border-radius:50%; background:#fff; position:absolute; }
        .ms-donut__value { z-index:1; text-align:center; color:var(--ms-ink); font-family:'Manrope'; font-size:1.45rem; font-weight:800; line-height:1; }
        .ms-donut__value small { display:block; font-family:'DM Sans'; font-size:.6rem; color:var(--ms-muted); font-weight:600; margin-top:.15rem; }

        .ms-progress { height:6px; border-radius:99px; background:#EDF1F5; overflow:hidden; margin-top:.35rem; }
        .ms-progress > span { display:block; height:100%; border-radius:99px; background:linear-gradient(90deg,var(--ms-teal),#38C7AA); }
        .ms-score-ring { width:82px; height:82px; border-radius:50%; display:grid; place-items:center; background:conic-gradient(var(--ms-teal) 96%, #EDF1F5 0); position:relative; }
        .ms-score-ring:after { content:''; width:62px; height:62px; border-radius:50%; background:#fff; position:absolute; }
        .ms-score-ring strong { position:relative; z-index:1; color:var(--ms-deep); font-family:'Manrope'; font-size:1.1rem; }

        .ms-callout { border-radius:9px; padding:.76rem .85rem; display:flex; align-items:flex-start; gap:.6rem; font-size:.7rem; line-height:1.45; }
        .ms-callout.info { background:#EAF3FB; color:#245781; border:1px solid #D5E8F7; }
        .ms-callout.warning { background:#FFF5EC; color:#A94F1F; border:1px solid #FFE2CD; }
        .ms-callout.danger { background:#FFF0F0; color:#A72F2F; border:1px solid #FFD9D9; }
        .ms-callout.success { background:#EAF8F4; color:#087662; border:1px solid #D2F0E7; }
        .ms-callout strong { display:block; margin-bottom:.08rem; color:inherit; }

        .ms-action-card { padding: .85rem .95rem; border-left:3px solid var(--ms-teal); }
        .ms-action-card.high { border-left-color:var(--ms-red); }
        .ms-action-card.medium { border-left-color:var(--ms-orange); }
        .ms-action-card.low { border-left-color:#4F91CB; }
        .ms-action-top { display:flex; justify-content:space-between; align-items:center; gap:.6rem; }
        .ms-action-title { font-size:.79rem; font-weight:800; color:#1B3553; margin:.38rem 0 .2rem; }
        .ms-action-copy { font-size:.68rem; color:var(--ms-muted); line-height:1.48; }
        .ms-action-meta { display:flex; flex-wrap:wrap; gap:.8rem; margin-top:.58rem; font-size:.62rem; color:var(--ms-muted); }
        .ms-action-meta strong { color:var(--ms-teal); }

        .ms-upload-zone {
            padding: 1.2rem; border:1.5px dashed #BCCADB; border-radius:10px;
            text-align:center; background:linear-gradient(160deg,#FBFCFE,#F6FAFD);
        }
        .ms-upload-zone__icon { width:46px;height:46px;border-radius:50%;display:grid;place-items:center;margin:0 auto .55rem;background:#EAF3FB;color:var(--ms-navy);font-size:1.2rem; }
        .ms-upload-zone__title { font-size:.82rem;font-weight:800;color:var(--ms-deep); }
        .ms-upload-zone__copy { font-size:.68rem;color:var(--ms-muted);margin-top:.2rem; }

        [data-testid="stMetric"] {
            background:#fff; border:1px solid var(--ms-border); border-radius:10px;
            padding:.75rem .85rem; box-shadow:0 5px 16px rgba(18,45,73,.04);
        }
        [data-testid="stMetricLabel"] p { font-size:.7rem; color:#40516A; font-weight:700; }
        [data-testid="stMetricValue"] { font-family:'Manrope'; color:var(--ms-ink); font-size:1.35rem; }
        [data-testid="stMetricDelta"] p { font-size:.65rem; }
        [data-testid="stVerticalBlockBorderWrapper"] {
            background:#fff !important;
            border:1px solid var(--ms-border) !important;
            border-radius:10px !important;
            box-shadow:0 5px 16px rgba(18,45,73,.045);
            overflow:hidden;
        }
        [data-testid="stVerticalBlockBorderWrapper"] > div { padding:.25rem .35rem .18rem; }

        .stButton > button, .stDownloadButton > button {
            border-radius:7px; min-height:37px; border:1px solid #DCE3EB;
            background:#fff; color:#31445E; font-size:.73rem; font-weight:700;
            box-shadow:0 2px 7px rgba(18,45,73,.035);
        }
        .stButton > button:hover, .stDownloadButton > button:hover { border-color:#9FB5CB; color:var(--ms-navy); background:#F9FBFD; }
        .stButton > button[kind="primary"], .stDownloadButton > button[kind="primary"] {
            background:var(--ms-navy); color:#fff; border-color:var(--ms-navy);
            box-shadow:0 5px 12px rgba(11,49,94,.16);
        }
        .stButton > button[kind="primary"]:hover, .stDownloadButton > button[kind="primary"]:hover { background:#092A50; color:#fff; }

        [data-baseweb="select"] > div, [data-testid="stDateInput"] input, [data-testid="stNumberInput"] input, [data-testid="stTextInput"] input {
            border-color:#DDE4EC !important; background:#fff !important; font-size:.73rem !important;
        }
        [data-testid="stDateInput"] label p, [data-testid="stSelectbox"] label p, [data-testid="stNumberInput"] label p,
        [data-testid="stTextInput"] label p, [data-testid="stMultiSelect"] label p, [data-testid="stFileUploader"] label p {
            font-size:.68rem; font-weight:700; color:#41516A;
        }
        [data-testid="stFileUploader"] section { background:#FBFCFE; border-color:#B8C7D7; padding:.65rem; }
        [data-testid="stFileUploader"] section > button { font-size:.7rem; }

        .stTabs [data-baseweb="tab-list"] { gap:1.4rem; border-bottom:1px solid var(--ms-border); }
        .stTabs [data-baseweb="tab"] { padding:.58rem .15rem; height:auto; font-size:.71rem; color:var(--ms-muted); }
        .stTabs [aria-selected="true"] { color:var(--ms-navy); font-weight:800; }
        .stTabs [data-baseweb="tab-highlight"] { background:var(--ms-teal); height:2px; }
        .stTabs [data-baseweb="tab-panel"] { padding-top:.75rem; }

        [data-testid="stDataFrame"] { border:1px solid var(--ms-border); border-radius:9px; overflow:hidden; }
        [data-testid="stDataFrame"] * { font-family:'DM Sans',sans-serif; }
        .stPlotlyChart { background:#fff; border-radius:8px; }
        hr { border-color:var(--ms-border); }

        .ms-kicker { font-size:.63rem; color:var(--ms-muted); text-transform:uppercase; letter-spacing:.07em; font-weight:800; }
        .ms-big-number { font-family:'Manrope'; font-size:1.8rem; font-weight:800; letter-spacing:-.05em; color:var(--ms-deep); line-height:1.15; }
        .ms-small-note { font-size:.65rem; color:var(--ms-muted); line-height:1.45; }
        .ms-empty { text-align:center; padding:1.4rem; color:var(--ms-muted); font-size:.72rem; border:1px dashed #CCD5DF; border-radius:8px; background:#FAFCFD; }
        .ms-footer { text-align:center; color:#8995A5; font-size:.62rem; padding:1rem 0 .2rem; }

        @media (max-width: 1180px) {
            section[data-testid="stSidebar"] { width:235px !important; min-width:235px !important; }
            .ms-flow { grid-template-columns:1fr 18px 1fr 18px 1fr 18px 1fr; }
            .ms-flow__copy { display:none; }
            .ms-rec-row { grid-template-columns:30px 1fr auto; }
            .ms-rec-row .ms-row-copy { display:none; }
            .ms-metric__foot span:last-child { display:none; }
            .ms-metric__value { font-size:1.16rem; }
        }
        @media (max-width: 850px) {
            [data-testid="stHeader"] {
                display: block !important;
                background: rgba(245,247,250,.94) !important;
                backdrop-filter: blur(8px);
            }
            .block-container { padding:.75rem .75rem 1.5rem; }
            .ms-flow { grid-template-columns:1fr 1fr; gap:.5rem; }
            .ms-flow__arrow { display:none; }
            .ms-page-title { font-size:1.3rem; }
            .ms-rec-row { grid-template-columns:28px 1fr; }
            .ms-rec-row .ms-impact { grid-column:2; text-align:left; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def logo_html() -> str:
    return """
    <div class="ms-brand">
      <div class="ms-brand__mark">
        <svg width="23" height="25" viewBox="0 0 24 26" fill="none" aria-hidden="true">
          <path d="M12 1.5L21 4.8V11.8C21 17.6 17.3 22.3 12 24.5C6.7 22.3 3 17.6 3 11.8V4.8L12 1.5Z" fill="white" fill-opacity=".96"/>
          <path d="M12 6.2L17 8V12C17 15.1 15.1 17.7 12 19.1C8.9 17.7 7 15.1 7 12V8L12 6.2Z" fill="#0B315E"/>
          <path d="M9.9 12.1L11.3 13.5L14.5 10.2" stroke="white" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>
        </svg>
      </div>
      <div class="ms-brand__name">MerchantShield</div>
    </div>
    <div class="ms-brand__tag">Merchant Risk &amp; Profitability Intelligence</div>
    """


def page_title(title: str, subtitle: str, eyebrow: str = "Merchant intelligence") -> None:
    st.markdown(
        f'<div class="ms-eyebrow">{html.escape(eyebrow)}</div>'
        f'<h1 class="ms-page-title">{html.escape(title)}</h1>'
        f'<p class="ms-page-subtitle">{html.escape(subtitle)}</p>',
        unsafe_allow_html=True,
    )


def card_open(
    title: str | None = None,
    action: str | None = None,
    subtitle: str | None = None,
    *,
    flush: bool = False,
) -> None:
    classes = "ms-card ms-card--flush" if flush else "ms-card"
    head = ""
    if title:
        right = f'<span class="ms-card__action">{html.escape(action)}</span>' if action else ""
        sub = f'<div class="ms-card__subtitle">{html.escape(subtitle)}</div>' if subtitle else ""
        head = f'<div class="ms-card__head"><div><div class="ms-card__title">{html.escape(title)}</div>{sub}</div>{right}</div>'
    st.markdown(f'<div class="{classes}">{head}', unsafe_allow_html=True)


def card_close() -> None:
    st.markdown("</div>", unsafe_allow_html=True)


def _sparkline_points(values: Iterable[float]) -> str:
    values = list(values)
    if not values:
        return "0,22 64,22"
    low, high = min(values), max(values)
    span = high - low or 1
    return " ".join(
        f"{i * 64 / max(len(values) - 1, 1):.1f},{25 - ((value - low) / span) * 21:.1f}"
        for i, value in enumerate(values)
    )


def metric_card(
    label: str,
    value: str,
    delta: str,
    *,
    positive: bool = True,
    spark: Iterable[float] | None = None,
    accent: str = TEAL,
    delta_tone: str | None = None,
    comparison_label: str = "vs previous period",
    show_arrow: bool = True,
) -> None:
    spark = list(spark or [2, 3, 2.8, 4, 3.7, 5.5, 5.2, 7])
    tone = delta_tone or ("positive" if positive else "negative")
    arrow = ("↑" if positive else "↓") if show_arrow else "•"
    st.markdown(
        f"""
        <div class="ms-metric">
          <div class="ms-metric__label">{html.escape(label)} <span class="ms-info">i</span></div>
          <div class="ms-metric__body">
            <div class="ms-metric__value">{html.escape(value)}</div>
            <svg class="ms-metric__spark" viewBox="0 0 64 28" preserveAspectRatio="none" aria-hidden="true">
              <defs><linearGradient id="spark-{abs(hash(label))}" x1="0" y1="0" x2="0" y2="1"><stop stop-color="{accent}" stop-opacity=".2"/><stop offset="1" stop-color="{accent}" stop-opacity="0"/></linearGradient></defs>
              <polyline points="{_sparkline_points(spark)}" fill="none" stroke="{accent}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
            </svg>
          </div>
          <div class="ms-metric__foot"><span class="ms-{tone}">{arrow} {html.escape(delta)}</span><span>{html.escape(comparison_label)}</span></div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def badge(label: str, tone: str | None = None) -> str:
    tone = (tone or label).lower().replace(" ", "-")
    if tone not in {
        "teal",
        "orange",
        "red",
        "blue",
        "gray",
        "healthy",
        "ready",
        "paid",
        "medium",
        "review",
        "processing",
        "high",
        "critical",
        "delayed",
        "exception",
        "new",
        "planned",
    }:
        tone = "gray"
    return f'<span class="ms-badge {tone}">{html.escape(str(label))}</span>'


def callout(title: str, body: str, tone: str = "info", icon: str = "✦") -> None:
    st.markdown(
        f'<div class="ms-callout {tone}"><span>{html.escape(icon)}</span><div><strong>{html.escape(title)}</strong>{html.escape(body)}</div></div>',
        unsafe_allow_html=True,
    )


def money(value: Any, *, compact: bool = False, signed: bool = False) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "₹0"
    sign = "-" if number < 0 else ("+" if signed and number > 0 else "")
    amount = abs(number)
    if compact:
        if amount >= 10_000_000:
            return f"{sign}₹{amount / 10_000_000:.1f}Cr"
        if amount >= 100_000:
            return f"{sign}₹{amount / 100_000:.1f}L"
        if amount >= 1_000:
            return f"{sign}₹{amount / 1_000:.1f}K"
    # Indian digit grouping without relying on the host locale.
    whole = str(int(round(amount)))
    if len(whole) > 3:
        last = whole[-3:]
        rest = whole[:-3]
        chunks = []
        while rest:
            chunks.insert(0, rest[-2:])
            rest = rest[:-2]
        whole = ",".join(chunks + [last])
    return f"{sign}₹{whole}"


def plot_layout(
    *, height: int = 260, showlegend: bool = True, margin: dict[str, int] | None = None
) -> dict[str, Any]:
    return {
        "height": height,
        "paper_bgcolor": "rgba(0,0,0,0)",
        "plot_bgcolor": "rgba(0,0,0,0)",
        "font": {"family": "DM Sans, Segoe UI, sans-serif", "size": 10, "color": MUTED},
        "margin": margin or {"l": 8, "r": 8, "t": 15, "b": 10},
        "showlegend": showlegend,
        "legend": {"orientation": "h", "y": 1.12, "x": 0, "font": {"size": 10}},
        "hoverlabel": {
            "bgcolor": DEEP_NAVY,
            "font": {"color": WHITE, "size": 11},
            "bordercolor": DEEP_NAVY,
        },
        "xaxis": {
            "showgrid": False,
            "zeroline": False,
            "linecolor": BORDER,
            "tickfont": {"size": 9},
        },
        "yaxis": {"gridcolor": "#EDF1F5", "zeroline": False, "tickfont": {"size": 9}},
    }


def footer() -> None:
    st.markdown(
        '<div class="ms-footer">MerchantShield · Financial clarity for growing merchants · Decision-support, not financial advice</div>',
        unsafe_allow_html=True,
    )
