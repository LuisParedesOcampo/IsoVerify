import streamlit as st
from pylinac import WinstonLutz
import tempfile
import os
import pandas as pd
import pydicom
import matplotlib.pyplot as plt
import warnings
from datetime import datetime

import trends

# -------------------------------
# 1. CONFIGURACIÓN INICIAL
# -------------------------------
st.set_page_config(
    page_title="IsoVerify | Winston–Lutz QA",
    page_icon="🎯",
    layout="wide",
    menu_items={'About': "🎯 IsoVerify | Online Winston–Lutz QA Analyzer based on Pylinac"}
)

warnings.filterwarnings('ignore')

# -------------------------------
# 2. GESTIÓN DE ESTADO (MEMORIA)
# -------------------------------
if "analysis_complete" not in st.session_state:
    st.session_state.analysis_complete = False
if "wl_metrics" not in st.session_state:
    st.session_state.wl_metrics = {}
if "wl_figures" not in st.session_state:
    st.session_state.wl_figures = {}
if "pdf_data" not in st.session_state:
    st.session_state.pdf_data = None
if "df_trend" not in st.session_state:
    st.session_state.df_trend = trends.empty_trend()
if "loaded_csv_id" not in st.session_state:
    st.session_state.loaded_csv_id = None
if "trend_unsaved" not in st.session_state:
    st.session_state.trend_unsaved = False

st.title("🎯 IsoVerify : Winston-Lutz Analysis")
st.info("Online clinical tool for Winston Lutz calculations based on Pylinac")

# -------------------------------
# 3. BARRA LATERAL (INPUTS)
# -------------------------------
with st.sidebar:
    st.header("Analysis Parameters")
    tolerance = st.number_input("Tolerance (mm)", value=trends.DEFAULT_TOLERANCE_MM, min_value=0.1, step=0.1)
    action_level = st.number_input(
        "Action level (mm)", value=trends.DEFAULT_ACTION_LEVEL_MM, min_value=0.1, step=0.1,
        help="Above this value the machine needs immediate engineering intervention."
    )
    if action_level < tolerance:
        st.warning("The action level is below the tolerance. The tolerance is used for both.")
        action_level = tolerance
    bb_size = st.number_input("BB Size (mm)", value=5.0, step=0.1)

# -------------------------------
# 4. LÓGICA DE ANÁLISIS (PROTEGIDA)
# -------------------------------
uploaded_files = st.file_uploader("Upload DICOM files", accept_multiple_files=True, type=["dcm"])

if st.button("▶️ Run Winston–Lutz Analysis"):
    if uploaded_files:
        with st.spinner("Analyzing geometry..."):
            try:
                # 1. Extraer fecha del PRIMER archivo antes de procesar todo
                # Asumimos que todos los archivos son de la misma sesión
                first_file = uploaded_files[0]
                first_file.seek(0)
                ds_head = pydicom.dcmread(first_file, stop_before_pixels=True)

                # Intentamos buscar ContentDate (EPID) o AcquisitionDate
                date_tag = ds_head.get("ContentDate") or ds_head.get("AcquisitionDate") or ds_head.get(
                    "InstanceCreationDate")
                time_tag = ds_head.get("ContentTime") or ds_head.get("AcquisitionTime") or "120000"

                # Formatear fecha DICOM (YYYYMMDD) a legible (YYYY-MM-DD HH:MM)
                if date_tag:
                    try:
                        full_dt = datetime.strptime(f"{date_tag}{time_tag[:4]}", "%Y%m%d%H%M")
                        formatted_date = full_dt.strftime("%Y-%m-%d %H:%M")
                    except:
                        formatted_date = datetime.now().strftime("%Y-%m-%d %H:%M")
                else:
                    formatted_date = datetime.now().strftime("%Y-%m-%d %H:%M")

                # Resetear puntero del archivo para que Pylinac lo lea bien
                first_file.seek(0)

                with tempfile.TemporaryDirectory() as tmpdir:
                    images_dir = os.path.join(tmpdir, "images")
                    os.mkdir(images_dir)
                    for index, uploaded_file in enumerate(uploaded_files):
                        uploaded_file.seek(0)
                        # El índice evita que dos archivos con el mismo nombre se sobrescriban
                        with open(os.path.join(images_dir, f"{index:04d}.dcm"), 'wb') as f:
                            f.write(uploaded_file.read())

                    wl = WinstonLutz(images_dir)
                    wl.analyze(bb_size_mm=bb_size)

                    res = wl.results_data()

                    st.session_state.wl_metrics = {
                        "date": formatted_date,  # <--- AQUÍ GUARDAMOS LA FECHA REAL
                        "max_2d": res.max_2d_cax_to_bb_mm,
                        "gantry_3d": res.gantry_3d_iso_diameter_mm,
                        "n_images": len(wl.images),
                        "bb_size": bb_size,
                        "shift_instructions": wl.bb_shift_instructions()
                    }

                    plt.close('all')
                    wl.plot_summary()
                    fig_summary = plt.gcf()
                    st.session_state.wl_figures["summary"] = fig_summary

                    individual_figs = []
                    for img in wl.images:
                        fig, ax = plt.subplots()
                        img.plot(ax=ax)
                        ax.axis('off')
                        label = f"G={img.gantry_angle:.0f}° C={img.collimator_angle:.0f}° T={img.couch_angle:.0f}°"
                        individual_figs.append((label, fig))
                    st.session_state.wl_figures["individual"] = individual_figs

                    pdf_path = os.path.join(tmpdir, "report.pdf")
                    wl.publish_pdf(pdf_path, metadata={
                        "Tolerance": f"{tolerance} mm", "Action level": f"{action_level} mm"
                    })
                    with open(pdf_path, "rb") as f:
                        st.session_state.pdf_data = f.read()

                    st.session_state.analysis_complete = True

            except Exception as e:
                st.error(f"Analysis Error: {e}")
                st.session_state.analysis_complete = False

# -------------------------------
# 5. VISUALIZACIÓN
# -------------------------------
if st.session_state.analysis_complete:
    metrics = st.session_state.wl_metrics

    st.divider()
    # Mostramos la fecha detectada para confirmación visual
    st.caption(f"📅 Image Acquisition Date: **{metrics.get('date', 'Unknown')}**")

    c1, c2, c3 = st.columns(3)
    c1.metric("Max 2D Distance", f"{metrics['max_2d']:.3f} mm")
    c2.metric("Gantry Iso (Ø)", f"{metrics['gantry_3d']:.3f} mm")

    status = trends.classify(metrics["max_2d"], tolerance, action_level)
    if status == trends.IN_TOLERANCE:
        c3.success(f"✅ PASS (Tol: {tolerance:g} mm)")
    elif status == trends.OUT_OF_TOLERANCE:
        c3.warning(f"⚠️ FAIL: out of tolerance (Tol: {tolerance:g} mm)")
    else:
        c3.error(f"⛔ FAIL: above action level ({action_level:g} mm)")
        st.error("**Immediate engineering intervention required.** "
                 f"Max 2D distance is {metrics['max_2d']:.3f} mm.")

    st.info(f"**🛠 Couch Shift:** {metrics['shift_instructions']}")

    if st.session_state.pdf_data:
        st.download_button("⬇️ Download Report (PDF)", st.session_state.pdf_data, "WL_Report.pdf", "application/pdf")

    t1, t2 = st.tabs(["Isocenter Summary", "Individual Images"])

    with t1:
        if "summary" in st.session_state.wl_figures:
            st.pyplot(st.session_state.wl_figures["summary"])

    with t2:
        if "individual" in st.session_state.wl_figures:
            cols = st.columns(3)
            for i, (title, fig) in enumerate(st.session_state.wl_figures["individual"]):
                with cols[i % 3]:
                    st.caption(title)
                    st.pyplot(fig)

# -------------------------------
# 6. TENDENCIA POR MÁQUINA
# -------------------------------
st.divider()
st.subheader("📈 Machine Trend")

trend_csv = st.file_uploader("Load a trend CSV", type="csv", help="It is merged with the results already shown below.")
# Cada archivo se carga una sola vez, para no pisar los resultados añadidos después
if trend_csv and trend_csv.file_id != st.session_state.loaded_csv_id:
    st.session_state.loaded_csv_id = trend_csv.file_id
    try:
        loaded, load_warnings = trends.load_trend_csv(trend_csv.getvalue())
        st.session_state.df_trend, n_added = trends.merge_trends(st.session_state.df_trend, loaded)
        st.success(f"{n_added} result(s) loaded.")
        for message in load_warnings:
            st.warning(message)
    except Exception as e:
        st.error(f"Could not read the CSV: {e}")

if st.session_state.analysis_complete:
    known_machines = sorted(st.session_state.df_trend["machine_id"].astype(str).unique())
    with st.form("add_result"):
        st.markdown(f"**Add the current result** ({st.session_state.wl_metrics['date']})")
        f1, f2, f3 = st.columns(3)
        machine_id = f1.selectbox(
            "Machine ID", known_machines, index=0 if len(known_machines) == 1 else None,
            accept_new_options=True, placeholder="Choose or type, e.g. Linac1"
        )
        operator = f2.text_input("Operator Initials")
        notes = f3.text_input("Notes")
        if st.form_submit_button("➕ Add to trend"):
            if not (machine_id or "").strip():
                st.error("Enter a machine ID first.")
            else:
                row = trends.make_row(
                    st.session_state.wl_metrics, machine_id, operator, notes, tolerance, action_level
                )
                st.session_state.df_trend, n_added = trends.merge_trends(st.session_state.df_trend, row)
                if n_added:
                    st.session_state.trend_unsaved = True
                    st.session_state.trend_machine = machine_id.strip()
                    st.success("Result added.")
                else:
                    st.info("This result is already in the trend.")

df_trend = st.session_state.df_trend
if df_trend.empty:
    st.caption("Load a CSV, or run an analysis and add its result, to see the trend.")
else:
    f1, f2, f3 = st.columns([2, 2, 1], vertical_alignment="bottom")
    machine = f1.selectbox("Machine", sorted(df_trend["machine_id"].astype(str).unique()), key="trend_machine")
    df_plot = trends.prepare_for_plot(df_trend, machine, tolerance, action_level)

    if df_plot.empty:
        st.info("This machine has no results that can be plotted.")
    else:
        first_day, last_day = df_plot["date"].min().date(), df_plot["date"].max().date()
        # La clave cambia con los datos, para que el rango incluya siempre los resultados nuevos
        date_range = f2.date_input(
            "Dates", value=(first_day, last_day), min_value=first_day, max_value=last_day,
            key=f"trend_dates_{machine}_{first_day}_{last_day}"
        )
        show_gantry = f3.checkbox("Gantry isocenter", value=True)
        if len(date_range) == 2:
            days = df_plot["date"].dt.date
            df_plot = df_plot[(days >= date_range[0]) & (days <= date_range[1])]

        if df_plot.empty:
            st.info("There are no results in these dates.")
        else:
            values = df_plot["max_2d_mm"]
            m1, m2, m3, m4 = st.columns(4)
            m1.metric(
                "Latest max 2D", f"{values.iloc[-1]:.3f} mm",
                delta=f"{values.iloc[-1] - values.iloc[-2]:+.3f} mm" if len(values) > 1 else None,
                delta_color="inverse"
            )
            m2.metric("Mean max 2D", f"{values.mean():.3f} mm")
            m3.metric("Out of tolerance", f"{int((values > tolerance).sum())} of {len(values)}")
            m4.metric("Above action level", f"{int((values > action_level).sum())} of {len(values)}")

            st.altair_chart(
                trends.build_chart(df_plot, tolerance, action_level, show_gantry), width="stretch"
            )
            st.caption("The limits apply to the max 2D distance, not to the gantry isocenter diameter. "
                       "Every point is judged with the limits set in the sidebar.")
            with st.expander("Results table"):
                st.dataframe(df_plot.sort_values("date", ascending=False), hide_index=True)

    if st.session_state.trend_unsaved:
        st.warning("You have new results. Download the CSV to keep them: this page does not store them.")


    def mark_saved():
        st.session_state.trend_unsaved = False


    d1, d2 = st.columns(2)
    d1.download_button(
        "⬇️ Download trend CSV (all machines)", df_trend.to_csv(index=False).encode("utf-8"),
        file_name="WL_Trend.csv", mime="text/csv", on_click=mark_saved
    )
    if d2.button("🗑️ Clear trend from this page"):
        st.session_state.df_trend = trends.empty_trend()
        st.session_state.trend_unsaved = False
        st.rerun()

# -------------------------------
# FOOTER / LEGAL
# -------------------------------
# Legal Disclaimer Section

st.divider()
st.subheader("⚠️ Disclaimer & Terms of Use")

st.markdown("""
<div style="background-color: #f8f9fa; padding: 20px; border-radius: 10px; border: 1px solid #dee2e6;">
    <p style="color: #6c757d; font-size: 0.9em;">
        <strong>Notice:</strong> This software is intended for <strong>educational and research purposes only</strong>. 
        It is not a medical device and has not been cleared by any regulatory body (FDA, CE, etc.) for clinical use.
    </p>
    <ul style="color: #6c757d; font-size: 0.85em;">
        <li><strong>Responsibility:</strong> The user assumes all responsibility for the interpretation and clinical application of the results provided by this tool.</li>
        <li><strong>Verification:</strong> Calculations must be independently verified by a certified Medical Physicist before any clinical decision.</li>
        <li><strong>Liability:</strong> The developers of IsoVerify shall not be held liable for any damages, clinical errors, or consequences arising from the use or misuse of this software.</li>
    </ul>
    <p style="color: #6c757d; font-size: 0.85em; font-style: italic;">
        By using this application, you acknowledge and agree to these terms.
    </p>
</div>
""", unsafe_allow_html=True)
# Contact & Collaboration Section
st.write("")  # Espacio en blanco
st.subheader("Contact & Feedback")
st.markdown("""
Are you interested in new features or have suggestions for future developments? 
I am open to collaborations and professional opportunities in Medical Physics and Software Development.

- **LinkedIn:** [Luis Fernando Paredes ](https://www.linkedin.com/in/lfparedes1/)
- **GitHub:** [Project Repository](https://github.com/LuisParedesOcampo/IsoVerify)
- **Email:** luisfernandoparedes2@gmail.com

*Developed by a Clinical Medical Physicist*
""")