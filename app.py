

import streamlit as st
import re
import ipaddress
import traceback

from pathlib import Path
from datetime import datetime

# Motor de Packet Tracer
try:
    from pkt_core import Lab
    PKT_CORE_AVAILABLE = True
except ImportError:
    Lab = None
    PKT_CORE_AVAILABLE = False


# =====================================================
# 1. CONFIGURACION GENERAL
# =====================================================

st.set_page_config(
    page_title="Cisco Network AI Studio",
    page_icon="🌐",
    layout="wide",
    initial_sidebar_state="expanded"
)

BASE_DIR = Path(__file__).resolve().parent
OUTPUT = BASE_DIR / "output"
OUTPUT.mkdir(parents=True, exist_ok=True)

PKT_FILE = OUTPUT / "Cisco_Network_Project.pkt"


# =====================================================
# 2. ESTADO DE LA APLICACION
# =====================================================

defaults = {
    "last_prompt": "",
    "pasted_text": "",
    "generated": False,
    "result": None
}

for key, value in defaults.items():
    if key not in st.session_state:
        st.session_state[key] = value


def clear_form():
    st.session_state.last_prompt = ""
    st.session_state.pasted_text = ""
    st.session_state.generated = False
    st.session_state.result = None

    if PKT_FILE.exists():
        PKT_FILE.unlink()


# =====================================================
# 3. ESTILOS
# =====================================================

st.markdown("""
<style>
.main {
    background-color: #f4f7fb;
}
.block-container {
    padding-top: 1.5rem;
}
.hero {
    background: linear-gradient(120deg,#10243e,#1769aa);
    color: white;
    padding: 25px;
    border-radius: 15px;
    margin-bottom: 20px;
}
.hero h1, .hero h3, .hero p {
    color: white;
}
.stButton button {
    border-radius: 9px;
    font-weight: bold;
    min-height: 42px;
}
</style>
""", unsafe_allow_html=True)


# =====================================================
# 4. MOTOR LOCAL DE ANALISIS
# =====================================================

def analyze_prompt(prompt, options):

    text = prompt.lower()

    # Cantidad de sedes

    match = re.search(
        r'(\d+)\s*(sedes|regionales|sucursales|oficinas)',
        text
    )

    if match:
        site_count = int(match.group(1))

    elif any(word in text for word in [
        "hospital", "salud", "clínica", "clinica"
    ]):
        site_count = 5

    else:
        site_count = 3

    site_count = max(1, min(site_count, 20))

    # VLAN

    vlan_numbers = re.findall(
        r'vlan\s*(\d+)',
        text
    )

    vlans = sorted(set(int(v) for v in vlan_numbers))

    if not vlans:
        vlans = [10, 20, 30, 40]

    # Computadores

    pcs_match = re.search(
        r'(\d+)\s*(?:pc|pcs|computadores|computadoras)',
        text
    )

    pcs_per_site = (
        int(pcs_match.group(1))
        if pcs_match else 2
    )

    pcs_per_site = max(1, min(pcs_per_site, 24))

    # Servicios

    services = []

    for service in [
        "dhcp", "dns", "http", "ftp", "email", "ntp"
    ]:
        if service in text:
            services.append(service.upper())

    # Servidores solicitados

    servers = 2 if any(
        word in text
        for word in ["servidor", "servidores", "dns", "http"]
    ) else 0

    # Ubicaciones

    locations = ["Sede Principal"] + [
        f"Sede Regional {i}"
        for i in range(1, 20)
    ]

    sites = []

    for i in range(site_count):

        site_number = i + 1

        vlan_networks = {}

        for vlan_index, vlan in enumerate(vlans):

            network = ipaddress.IPv4Network(
                f"10.{site_number}.{vlan_index}.0/24"
            )

            vlan_networks[str(vlan)] = {
                "network": str(network),
                "gateway": str(network.network_address + 1),
                "mask": str(network.netmask)
            }

        sites.append({
            "name": locations[i],
            "router": f"R{site_number}",
            "switch": f"SW{site_number}",
            "computers": pcs_per_site,
            "vlans": vlans,
            "vlan_networks": vlan_networks
        })

    return {
        "project_name": "Cisco_Network_Project",
        "site_count": site_count,
        "routers": site_count,
        "switches": site_count,
        "pcs_per_site": pcs_per_site,
        "servers": servers,
        "vlans": vlans,
        "services": services,
        "sites": sites,
        "options": options,
        "created": datetime.now().isoformat()
    }


# =====================================================
# 5. CONFIGURACION ROUTER
# =====================================================

def generate_router_config(site):

    config = [
        "enable",
        "configure terminal",
        f"hostname {site['router']}",
        "no ip domain-lookup",
        "service password-encryption",
        "enable secret Cisco123",
        "interface GigabitEthernet0/0",
        "no ip address",
        "no shutdown"
    ]

    for vlan in site["vlans"]:

        network = site["vlan_networks"][str(vlan)]

        config.extend([
            f"interface GigabitEthernet0/0.{vlan}",
            f"description VLAN_{vlan}",
            f"encapsulation dot1Q {vlan}",
            f"ip address {network['gateway']} {network['mask']}",
            "no shutdown"
        ])

    config.extend([
        "end",
        "write memory"
    ])

    return config


# =====================================================
# 6. CONFIGURACION SWITCH
# =====================================================

def generate_switch_config(site):

    config = [
        "enable",
        "configure terminal",
        f"hostname {site['switch']}",
        "no ip domain-lookup"
    ]

    for vlan in site["vlans"]:

        config.extend([
            f"vlan {vlan}",
            f"name VLAN_{vlan}"
        ])

    config.extend([
        "interface GigabitEthernet0/1",
        "description TRONCAL_ROUTER",
        "switchport mode trunk",
        "no shutdown"
    ])

    default_vlan = site["vlans"][0]

    for pc_number in range(1, site["computers"] + 1):

        config.extend([
            f"interface FastEthernet0/{pc_number}",
            f"description PC_{pc_number}",
            "switchport mode access",
            f"switchport access vlan {default_vlan}",
            "spanning-tree portfast",
            "no shutdown"
        ])

    config.extend([
        "end",
        "write memory"
    ])

    return config


# =====================================================
# 7. CONFIGURACION COMPUTADORES
# =====================================================

def generate_pc_config(site, site_index):

    vlan = site["vlans"][0]

    network = site["vlan_networks"][str(vlan)]

    computers = []

    for pc_number in range(1, site["computers"] + 1):

        computers.append({
            "name": f"PC{site_index}_{pc_number}",
            "ip": f"10.{site_index}.0.{10 + pc_number}",
            "mask": network["mask"],
            "gateway": network["gateway"],
            "vlan": vlan
        })

    return computers


# =====================================================
# 8. GENERAR TODAS LAS CONFIGURACIONES
# =====================================================

def generate_all_configs(project):

    configurations = {}
    pc_configurations = {}

    for index, site in enumerate(project["sites"], start=1):

        configurations[f"{site['router']}.txt"] = (
            generate_router_config(site)
        )

        configurations[f"{site['switch']}.txt"] = (
            generate_switch_config(site)
        )

        pc_configurations[site["name"]] = (
            generate_pc_config(site, index)
        )

    return configurations, pc_configurations


# =====================================================
# 9. VALIDACION
# =====================================================

def validate_project(project):

    errors = []
    warnings = []

    if project["site_count"] < 1:
        errors.append("No existen sedes.")

    if project["routers"] != project["site_count"]:
        errors.append("Cantidad incorrecta de routers.")

    if project["switches"] != project["site_count"]:
        errors.append("Cantidad incorrecta de switches.")

    for vlan in project["vlans"]:

        if vlan < 1 or vlan > 4094:
            errors.append(f"VLAN inválida: {vlan}")

    if len(project["vlans"]) != len(set(project["vlans"])):
        errors.append("Existen VLAN duplicadas.")

    if project["pcs_per_site"] < 1:
        errors.append("No hay computadores configurados.")

    if not project["services"]:
        warnings.append("No se identificaron servicios de red.")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings
    }


# =====================================================
# 10. CONVERTIR CONFIGURACION A TEXTO IOS
# =====================================================

def config_to_text(config):

    return "\n".join(config)


# =====================================================
# 11. GENERADOR PKT
# =====================================================

def generate_real_pkt(project, configurations):

    if not PKT_CORE_AVAILABLE:
        raise RuntimeError(
            "No se encontró pkt_core. "
            "Instala o configura el motor de exportación "
            "compatible con Cisco Packet Tracer."
        )

    # Eliminar archivo anterior para evitar
    # descargar un proyecto viejo por error.

    if PKT_FILE.exists():
        PKT_FILE.unlink()

    lab = Lab()

    for index, site in enumerate(project["sites"]):

        number = index + 1

        y_position = 150 + (index * 250)

        # ---------------------------------------------
        # ROUTER
        # ---------------------------------------------

        router = lab.add_device(
            model="Router_2901",
            name=site["router"],
            x=150,
            y=y_position,
            ios_config=generate_router_config(site)
        )

        # ---------------------------------------------
        # SWITCH
        # ---------------------------------------------

        switch = lab.add_device(
            model="2960-24TT",
            name=site["switch"],
            x=450,
            y=y_position,
            ios_config=generate_switch_config(site)
        )

        # ---------------------------------------------
        # CONEXION ROUTER - SWITCH
        # ---------------------------------------------

        lab.connect(
            router,
            "GigabitEthernet0/0",
            switch,
            "GigabitEthernet0/1"
        )

        # ---------------------------------------------
        # COMPUTADORES
        # ---------------------------------------------

        vlan = site["vlans"][0]

        network = site["vlan_networks"][str(vlan)]

        for pc_number in range(
            1,
            site["computers"] + 1
        ):

            pc_ip = f"10.{number}.0.{10 + pc_number}"

            pc = lab.add_device(
                model="PC-PT",
                name=f"PC{number}_{pc_number}",
                x=700 + (pc_number * 120),
                y=y_position,
                pc_ip=(
                    pc_ip,
                    network["mask"],
                    network["gateway"]
                )
            )

            lab.connect(
                switch,
                f"FastEthernet0/{pc_number}",
                pc,
                "FastEthernet0"
            )

    # ---------------------------------------------
    # EXPORTAR ARCHIVO NATIVO
    # ---------------------------------------------

    lab.export(str(PKT_FILE))

    # ---------------------------------------------
    # COMPROBAR ARCHIVO
    # ---------------------------------------------

    if not PKT_FILE.exists():

        raise RuntimeError(
            "El motor no generó el archivo .pkt."
        )

    if PKT_FILE.stat().st_size == 0:

        raise RuntimeError(
            "El archivo .pkt está vacío."
        )

    return PKT_FILE


# =====================================================
# 12. BARRA LATERAL
# =====================================================

with st.sidebar:

    st.title("🌐 Network AI Studio")

    st.caption("Generador local de redes Cisco")

    st.divider()

    st.subheader("Configuración")

    simulator = st.selectbox(
        "Simulador",
        ["Cisco Packet Tracer"]
    )

    version = st.selectbox(
        "Versión",
        ["8.2", "9.x", "Otra"]
    )

    level = st.selectbox(
        "Nivel del proyecto",
        ["Básico", "Intermedio", "Avanzado", "Completo"]
    )

    st.subheader("Elementos")

    logical = st.checkbox("Generar vista Logical", True)
    physical = st.checkbox("Generar vista Physical", True)
    images = st.checkbox("Imágenes de referencia", True)
    configs = st.checkbox("Generar configuraciones Cisco", True)
    validate = st.checkbox("Validar conexiones", True)

    st.divider()

    if PKT_CORE_AVAILABLE:
        st.success("Motor pkt_core importado.")
    else:
        st.error("Motor pkt_core no disponible.")

    st.caption("Cisco Network AI Studio v3.1")


# =====================================================
# 13. ENCABEZADO
# =====================================================

st.markdown("""
<div class="hero">
<h1>🚀 Cisco Network AI Studio Franchescoly</h1>
<h3>Generador local de proyectos Cisco</h3>
<p>
Diseña topologías, configura routers y switches,
genera proyectos de red y prepara archivos Packet Tracer.
</p>
</div>
""", unsafe_allow_html=True)


# =====================================================
# 14. PROMPT
# =====================================================

st.subheader("📝 Describe tu proyecto de red")

prompt = st.text_area(
    "Descripción del proyecto",
    key="last_prompt",
    placeholder=(
        "Diseña una red hospitalaria en San Andrés "
        "con cinco sedes, routers Cisco, switches, "
        "VLAN 10, 20, 30 y 40, servidores DNS, DHCP y HTTP."
    ),
    height=200,
    label_visibility="collapsed"
)


# =====================================================
# 15. ARCHIVOS ADJUNTOS
# =====================================================

st.subheader("📎 Adjuntar documentos e imágenes")

uploaded_files = st.file_uploader(
    "Selecciona documentos e imágenes",
    type=[
        "pdf", "docx", "doc", "txt",
        "csv", "png", "jpg", "jpeg",
        "webp", "py", "pkt"
    ],
    accept_multiple_files=True
)

st.caption(
    "Los archivos adjuntos quedan disponibles en la interfaz. "
    "Esta versión todavía no interpreta automáticamente "
    "su contenido para construir la topología."
)

pasted_text = st.text_area(
    "📋 Información adicional",
    key="pasted_text",
    placeholder="Pega aquí requisitos técnicos adicionales..."
)


# =====================================================
# 16. BOTONES
# =====================================================

col1, col2, col3 = st.columns([1, 1, 2])

with col1:

    generate = st.button(
        "🚀 GENERAR PROYECTO",
        type="primary",
        use_container_width=True
    )

with col2:

    st.button(
        "🗑️ LIMPIAR",
        on_click=clear_form,
        use_container_width=True
    )

with col3:

    st.caption(
        "Motor local Python. Sin dependencia de OpenAI."
    )


# =====================================================
# 17. GENERACION DEL PROYECTO
# =====================================================

if generate:

    if not prompt.strip():

        st.warning(
            "Escribe los requisitos del proyecto."
        )

    else:

        try:

            project_options = {
                "simulator": simulator,
                "version": version,
                "level": level,
                "logical": logical,
                "physical": physical,
                "images": images,
                "configs": configs,
                "validate": validate
            }

            complete_prompt = prompt.strip()

            if pasted_text.strip():

                complete_prompt += (
                    "\n\nINFORMACION ADICIONAL:\n"
                    + pasted_text.strip()
                )

            with st.spinner(
                "Construyendo proyecto Cisco Packet Tracer..."
            ):

                # 1. Analizar requisitos

                project = analyze_prompt(
                    complete_prompt,
                    project_options
                )

                # 2. Generar configuraciones

                generated_configs, pc_configurations = (
                    generate_all_configs(project)
                )

                # 3. Validar proyecto

                validation = validate_project(project)

                if validate and not validation["valid"]:

                    raise ValueError(
                        str(validation["errors"])
                    )

                # 4. Generar proyecto PKT

                if not PKT_CORE_AVAILABLE:

                    raise RuntimeError(
                        "No se puede generar el .pkt porque "
                        "pkt_core no está disponible."
                    )

                pkt_path = generate_real_pkt(
                    project,
                    generated_configs
                )

                # 5. Guardar resultados

                result = {
                    "project": project,
                    "configs": generated_configs,
                    "pc_configurations": pc_configurations,
                    "validation": validation,
                    "pkt_file": str(pkt_path)
                }

                st.session_state.result = result

                st.session_state.generated = True

                st.success(
                    "Proyecto procesado y archivo .pkt generado."
                )

        except Exception as error:

            st.session_state.generated = False

            st.session_state.result = None

            st.error(
                f"Error de generación: {error}"
            )

            with st.expander("Detalles técnicos"):

                st.code(
                    traceback.format_exc(),
                    language="python"
                )


# =====================================================
# 18. CENTRO DE RESULTADOS
# =====================================================

if st.session_state.generated:

    result = st.session_state.result

    project = result["project"]

    validation = result["validation"]

    st.divider()

    st.subheader("📊 Centro de resultados")

    col1, col2, col3, col4 = st.columns(4)

    col1.metric("Sedes", project["site_count"])
    col2.metric("Routers", project["routers"])
    col3.metric("Switches", project["switches"])

    col4.metric(
        "Computadores",
        project["site_count"] * project["pcs_per_site"]
    )

    tab1, tab2, tab3, tab4, tab5 = st.tabs([
        "Logical",
        "Physical",
        "Configuraciones",
        "Validación",
        "Exportación"
    ])

    # -------------------------------------------------
    # TAB 1: LOGICAL
    # -------------------------------------------------

    with tab1:

        st.subheader("Topología lógica")

        st.write("Nombre:", project["project_name"])

        st.write("Sedes:", project["site_count"])

        st.write("VLAN:", project["vlans"])

        st.write("Servicios:", project["services"])

        for site in project["sites"]:

            with st.expander(site["name"]):

                st.write("Router:", site["router"])
                st.write("Switch:", site["switch"])
                st.write("VLAN:", site["vlans"])
                st.write("Direccionamiento:", site["vlan_networks"])

    # -------------------------------------------------
    # TAB 2: PHYSICAL
    # -------------------------------------------------

    with tab2:

        st.subheader("Infraestructura física")

        for site in project["sites"]:

            with st.expander(site["name"]):

                st.write("Router:", site["router"])
                st.write("Switch:", site["switch"])

                st.write(
                    "Computadores:",
                    site["computers"]
                )

                st.write(
                    "Conexión Router G0/0 → Switch G0/1"
                )

                for pc_number in range(
                    1,
                    site["computers"] + 1
                ):

                    st.write(
                        f"Switch Fa0/{pc_number} → "
                        f"PC{project['sites'].index(site)+1}_{pc_number}"
                    )

    # -------------------------------------------------
    # TAB 3: CONFIGURACIONES
    # -------------------------------------------------

    with tab3:

        st.subheader("Configuraciones Cisco IOS")

        for filename, content in result["configs"].items():

            with st.expander(filename):

                st.code(
                    config_to_text(content),
                    language="bash"
                )

                st.download_button(
                    label=f"Descargar {filename}",
                    data=config_to_text(content),
                    file_name=filename,
                    mime="text/plain",
                    key=f"download_{filename}"
                )

        st.subheader("Direccionamiento de computadores")

        for site_name, computers in (
            result["pc_configurations"].items()
        ):

            with st.expander(site_name):

                st.table(computers)

    # -------------------------------------------------
    # TAB 4: VALIDACION
    # -------------------------------------------------

    with tab4:

        st.subheader("Validación del proyecto")

        if validation["valid"]:

            st.success(
                "Validaciones básicas superadas."
            )

        else:

            st.error(
                "Se encontraron errores."
            )

        for error in validation["errors"]:

            st.error(error)

        for warning in validation["warnings"]:

            st.warning(warning)

    # -------------------------------------------------
    # TAB 5: EXPORTACION PKT
    # -------------------------------------------------

    with tab5:

        st.subheader(
            "📦 Descargar proyecto Cisco Packet Tracer"
        )

        pkt_path = Path(result["pkt_file"])

        if pkt_path.exists() and pkt_path.is_file():

            file_size = pkt_path.stat().st_size

            if file_size > 0:

                st.success(
                    "Archivo .PKT generado y disponible."
                )

                st.write(
                    f"Nombre: {pkt_path.name}"
                )

                st.write(
                    f"Tamaño: {file_size / 1024:.2f} KB"
                )

                st.download_button(
                    label="📦 DESCARGAR ARCHIVO .PKT",
                    data=pkt_path.read_bytes(),
                    file_name="Cisco_Network_Project.pkt",
                    mime="application/octet-stream",
                    use_container_width=True,
                    key="download_pkt"
                )

            else:

                st.error(
                    "El archivo .PKT está vacío."
                )

        else:

            st.error(
                "No se encontró el archivo .PKT."
            )

else:

    st.info(
        "Describe tu proyecto y pulsa GENERAR PROYECTO."
    )


# =====================================================
# 19. PIE DE PAGINA
# =====================================================

st.divider()

st.caption(
    "Cisco Network AI Studio Franchescoly | "
    "Versión 3.1 | Motor local Python | "
    "Exportación Packet Tracer"
)

