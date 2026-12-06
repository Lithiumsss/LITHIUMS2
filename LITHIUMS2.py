import gc
import json
import os
import shutil
import time
import psutil
from selenium import webdriver
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.firefox.service import Service
from webdriver_manager.firefox import GeckoDriverManager

# =========================================================================
# CONFIGURACIÓN DE LINKS - LITHIUMS2 (SOLO PRESENCIA EN CHAT, SIN ENVÍO DE MENSAJES)
# =========================================================================
LINKS = [
    "https://casino.virtualsoft.tech/game/play/?gameid=203831&mode=real&provider=undefined&lan=es&partnerid=8&token=0P14981349Pb57jxwadv6msy4wyo3b&balance=0&currency=USD&userid=14941327&isMobile=false",
    "https://casino.virtualsoft.tech/game/play/?gameid=203831&mode=real&provider=undefined&lan=es&partnerid=8&token=0P14981353Pc6mvqajybkabm5jaotz&balance=0&currency=USD&userid=14941331&isMobile=false",
    "https://casino.virtualsoft.tech/game/play/?gameid=203831&mode=real&provider=undefined&lan=es&partnerid=8&token=0P14981358P2e31ja7gy1uen58gs9q&balance=0&currency=USD&userid=14941336&isMobile=false",
    "https://casino.virtualsoft.tech/game/play/?gameid=203831&mode=real&provider=undefined&lan=es&partnerid=8&token=0P14981365P3mlw54tgm743wth4egb&balance=0&currency=USD&userid=14941343&isMobile=false",
    "https://casino.virtualsoft.tech/game/play/?gameid=203831&mode=real&provider=undefined&lan=es&partnerid=8&token=0P14981372Ph0jttbswtb4stz69m82&balance=0&currency=USD&userid=14941350&isMobile=false",
    "https://casino.virtualsoft.tech/game/play/?gameid=203831&mode=real&provider=undefined&lan=es&partnerid=8&token=0P14981380Papxblpuhufqp5x14k2n&balance=0&currency=USD&userid=14941358&isMobile=false"
]
LINKS = [link.strip() for link in LINKS if link and link.strip() and not link.strip().startswith("PEGA_AQUI_")]

INSTANCIA_NOMBRE = "LITHIUMS2"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REPORTE_FILE = os.path.join(BASE_DIR, "reporte_tabs_lithiums2.json")

DURACION_SESION_SEGUNDOS = 3 * 60 * 60  # 3 horas
INTERVALO_CHEQUEO_SEGUNDOS = 20.0
PAUSA_RECARGA_TAB = 5.0
MAX_FALLOS_ANTES_RECARGA = 3

FRASES_RESTRINGIDO = (
    "el acceso al chat está restringido",
    "el acceso al chat esta restringido",
    "chat está restringido",
    "chat esta restringido",
    "último(s) 7 día(s)",
    "ultimo(s) 7 dia(s)",
    "25pen",
)

FRASES_RECONECTANDO = (
    "reconectando",
    "reeconectando",
    "reconnecting",
    "sin conexión",
    "sin conexion",
    "desconectado",
)


def extraer_tag_link(url, idx):
    for param in ("userid=", "partnerid=", "gameid="):
        if param in url:
            val = url.split(param, 1)[1].split("&", 1)[0]
            return f"TAB-{idx+1}({param.rstrip('=')}:{val})"
    return f"TAB-{idx+1}"


def iniciar_firefox():
    opt = Options()
    opt.add_argument("-headless")
    opt.set_preference("browser.cache.disk.enable", False)
    opt.set_preference("browser.cache.memory.enable", False)
    opt.set_preference("browser.cache.offline.enable", False)
    opt.set_preference("network.http.use-cache", False)
    opt.set_preference("permissions.default.image", 2)

    service = Service(GeckoDriverManager().install())
    driver = webdriver.Firefox(service=service, options=opt)
    try:
        driver.set_window_size(1920, 1080)
    except WebDriverException:
        pass
    return driver


def leer_texto_contexto(dr):
    try:
        cuerpo = dr.find_element(By.TAG_NAME, "body")
        return (cuerpo.text or "").strip().lower()
    except WebDriverException:
        return ""


def inspeccionar_estado_tab(dr, handle):
    estado = "ACTIVO"
    try:
        dr.switch_to.window(handle)
        dr.switch_to.default_content()

        texto_raiz = leer_texto_contexto(dr)
        for frase in FRASES_RESTRINGIDO:
            if frase in texto_raiz:
                return "RESTRINGIDO"
        for frase in FRASES_RECONECTANDO:
            if frase in texto_raiz:
                estado = "RECONECTANDO"

        iframes = dr.find_elements(By.TAG_NAME, "iframe")
        for frame in iframes:
            try:
                dr.switch_to.frame(frame)
                texto_frame = leer_texto_contexto(dr)
                for frase in FRASES_RESTRINGIDO:
                    if frase in texto_frame:
                        return "RESTRINGIDO"
                for frase in FRASES_RECONECTANDO:
                    if frase in texto_frame:
                        estado = "RECONECTANDO"
                dr.switch_to.default_content()
            except WebDriverException:
                try:
                    dr.switch_to.default_content()
                except WebDriverException:
                    pass

        if not texto_raiz and not iframes:
            return "SIN_CARGA"

        return estado
    except WebDriverException:
        return "ERROR"
    finally:
        try:
            dr.switch_to.default_content()
        except WebDriverException:
            pass


def abrir_tabs_uno_tras_otro(dr):
    print(f"⏳ [{INSTANCIA_NOMBRE} PRESENCIA] Abriendo {len(LINKS)} tabs uno tras otro (sin enviar mensajes)...", flush=True)
    tabs = []
    for i, url in enumerate(LINKS):
        tag = extraer_tag_link(url, i)
        try:
            if i == 0:
                dr.get(url)
            else:
                dr.switch_to.window(dr.window_handles[-1])
                dr.execute_script("window.open(arguments[0], '_blank');", url)
                time.sleep(0.5)
                dr.switch_to.window(dr.window_handles[-1])
                dr.get(url)

            time.sleep(1.5)
            handle = dr.window_handles[-1]
            estado_ini = inspeccionar_estado_tab(dr, handle)
            trabaja = estado_ini in ("ACTIVO", "RESTRINGIDO")

            tabs.append({
                "idx": i,
                "label": tag,
                "url": url,
                "handle": handle,
                "estado": estado_ini,
                "trabaja": trabaja,
                "fallos": 0 if trabaja else 1,
                "recargas": 0,
                "ultimo_cambio": time.strftime("%Y-%m-%d %H:%M:%S"),
            })
            print(f"    • {tag} -> Estado inicial: {estado_ini} | Trabaja: {'SI' if trabaja else 'NO'}", flush=True)
        except WebDriverException as e:
            print(f"    ⚠️ {tag} -> Error al abrir: {e}", flush=True)
            tabs.append({
                "idx": i,
                "label": tag,
                "url": url,
                "handle": None,
                "estado": "ERROR",
                "trabaja": False,
                "fallos": 1,
                "recargas": 0,
                "ultimo_cambio": time.strftime("%Y-%m-%d %H:%M:%S"),
            })
        time.sleep(0.6)

    return tabs


def guardar_reporte_supervisor(tabs, inicio_ts, fin_ts=None, motivo_cierre="EN_CURSO"):
    resumen_tabs = []
    trabajan = []
    no_trabajan = []

    for t in tabs:
        item = {
            "tab_num": t["idx"] + 1,
            "label": t["label"],
            "estado_actual": t["estado"],
            "trabaja": bool(t["trabaja"]),
            "fallos": t["fallos"],
            "recargas": t["recargas"],
            "ultimo_cambio": t["ultimo_cambio"],
            "url": t["url"],
        }
        resumen_tabs.append(item)
        if t["trabaja"]:
            trabajan.append(t["label"])
        else:
            no_trabajan.append(t["label"])

    payload = {
        "instancia": INSTANCIA_NOMBRE,
        "motivo": motivo_cierre,
        "inicio": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(inicio_ts)),
        "fin": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(fin_ts)) if fin_ts else None,
        "duracion_objetivo_horas": DURACION_SESION_SEGUNDOS / 3600.0,
        "total_tabs": len(tabs),
        "total_trabajan": len(trabajan),
        "total_no_trabajan": len(no_trabajan),
        "tabs_que_trabajan": trabajan,
        "tabs_que_no_trabajan": no_trabajan,
        "detalle": resumen_tabs,
    }

    tmp_file = REPORTE_FILE + ".tmp"
    try:
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp_file, REPORTE_FILE)
    except OSError:
        pass


def matar_arbol_proceso(pid):
    if not pid:
        return
    try:
        proc = psutil.Process(pid)
        for hijo in proc.children(recursive=True):
            try:
                hijo.kill()
            except psutil.Error:
                pass
        try:
            proc.kill()
        except psutil.Error:
            pass
    except psutil.Error:
        pass


def limpiar_cache_y_temporales():
    for root, dirs, files in os.walk(BASE_DIR):
        for d in list(dirs):
            if d == "__pycache__":
                shutil.rmtree(os.path.join(root, d), ignore_errors=True)
                dirs.remove(d)
        for fname in files:
            if fname.endswith((".tmp", ".log")) or fname.startswith("geckodriver"):
                try:
                    os.remove(os.path.join(root, fname))
                except OSError:
                    pass
    gc.collect()


def cerrar_todo_limpio(dr, pid):
    try:
        if dr:
            dr.quit()
    except WebDriverException:
        pass
    matar_arbol_proceso(pid)
    limpiar_cache_y_temporales()


def run():
    if not LINKS:
        print(f"⚠️ [{INSTANCIA_NOMBRE} PRESENCIA] No hay enlaces configurados en LINKS.", flush=True)
        return

    inicio_ts = time.time()
    fin_objetivo_ts = inicio_ts + DURACION_SESION_SEGUNDOS
    dr = None
    pid = None
    tabs = []
    motivo = "COMPLETADO_3_HORAS"

    try:
        dr = iniciar_firefox()
        pid = dr.service.process.pid if dr.service and dr.service.process else None

        tabs = abrir_tabs_uno_tras_otro(dr)
        guardar_reporte_supervisor(tabs, inicio_ts, motivo_cierre="INICIADO")

        print(
            f"🟢 [{INSTANCIA_NOMBRE} PRESENCIA] Tabs abiertos y permaneciendo activos por 3 horas "
            f"(fin estimado: {time.strftime('%H:%M:%S', time.localtime(fin_objetivo_ts))}). Cero mensajes.",
            flush=True,
        )

        while time.time() < fin_objetivo_ts:
            restante = fin_objetivo_ts - time.time()
            dormir = min(INTERVALO_CHEQUEO_SEGUNDOS, max(0.5, restante))
            time.sleep(dormir)

            if time.time() >= fin_objetivo_ts:
                break

            for t in tabs:
                if time.time() >= fin_objetivo_ts:
                    break

                if not t["handle"] or t["handle"] not in dr.window_handles:
                    t["estado"] = "CERRADO"
                    t["trabaja"] = False
                    t["fallos"] += 1
                else:
                    nuevo_estado = inspeccionar_estado_tab(dr, t["handle"])
                    if nuevo_estado != t["estado"]:
                        t["estado"] = nuevo_estado
                        t["ultimo_cambio"] = time.strftime("%Y-%m-%d %H:%M:%S")

                    if nuevo_estado in ("ACTIVO", "RESTRINGIDO"):
                        t["trabaja"] = True
                        t["fallos"] = 0
                    else:
                        t["trabaja"] = False
                        t["fallos"] += 1

                if not t["trabaja"] and t["fallos"] >= MAX_FALLOS_ANTES_RECARGA:
                    try:
                        print(f"    🔄 [{t['label']}] Estado {t['estado']} -> Recargando tab...", flush=True)
                        if t["handle"] and t["handle"] in dr.window_handles:
                            dr.switch_to.window(t["handle"])
                            dr.get(t["url"])
                        else:
                            dr.switch_to.window(dr.window_handles[-1])
                            dr.execute_script("window.open(arguments[0], '_blank');", t["url"])
                            time.sleep(0.5)
                            t["handle"] = dr.window_handles[-1]
                            dr.switch_to.window(t["handle"])
                            dr.get(t["url"])

                        time.sleep(PAUSA_RECARGA_TAB)
                        t["recargas"] += 1
                        est_post = inspeccionar_estado_tab(dr, t["handle"])
                        t["estado"] = est_post
                        t["trabaja"] = est_post in ("ACTIVO", "RESTRINGIDO")
                        t["ultimo_cambio"] = time.strftime("%Y-%m-%d %H:%M:%S")
                        if t["trabaja"]:
                            t["fallos"] = 0
                    except WebDriverException:
                        t["estado"] = "ERROR"
                        t["trabaja"] = False

            guardar_reporte_supervisor(tabs, inicio_ts, motivo_cierre="MONITOREANDO")
            activos_cnt = sum(1 for x in tabs if x["trabaja"])
            mins_rest = max(0.0, (fin_objetivo_ts - time.time()) / 60.0)
            print(
                f"📡 [{INSTANCIA_NOMBRE}] Trabajando: {activos_cnt}/{len(tabs)} tabs | "
                f"Restante: {mins_rest:.1f} min | Sin envío de mensajes",
                flush=True,
            )

    except Exception as e:
        motivo = f"ERROR_SESION: {e}"
        print(f"⚠️ [{INSTANCIA_NOMBRE} PRESENCIA] Error: {e}", flush=True)
    finally:
        fin_real = time.time()
        if tabs:
            guardar_reporte_supervisor(tabs, inicio_ts, fin_ts=fin_real, motivo_cierre=motivo)
        cerrar_todo_limpio(dr, pid)
        print(f"🧹 [{INSTANCIA_NOMBRE} PRESENCIA] 3 horas cumplidas, caché limpiada y listo para tu supervisor.", flush=True)


if __name__ == "__main__":
    run()
