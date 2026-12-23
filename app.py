from pathlib import Path
import time, secrets, hashlib, io
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import streamlit as st
import streamlit.components.v1 as components
import json, re, http.client

import pandas as pd

st.set_page_config(page_title="Llamadas · Casa Dorada",page_icon="☎",layout="centered")
S=st.session_state
TZ=ZoneInfo("America/Mazatlan")
TRANSFER="Transferencia a otro departamento"
MOTIVOS=["Confirmación","Cotización","Transportación","Modificación","Time Share Owner","Daypass",TRANSFER,"All Inclusive","Información general del hotel","Upgrade","Dudas Hotelverse","Agente de OTA (Expedia u otra)","Seguimiento","Cancelación","Queja","Otro"]
DESTINOS=["Spa","Recepción","Concierge","Member Services","Actividades","Grupos y Bodas"]
RESULTADOS=["Cotización enviada","Seguimiento","Resuelto","Llamada cortada por conexión"]
browser=components.declare_component("cd_sesion",path=str(Path(__file__).parent/"interfaz"))
st.markdown("""<style>
.block-container{padding-top:3rem;max-width:950px}
.stButton button{min-height:64px;border-radius:14px;border-color:#a7c4c2}
.stButton button p{font-weight:600;font-size:16px}
.st-key-fin button{min-height:64px;border-radius:14px;font-weight:600;background:#ab3744!important;border:0;color:white!important}
.st-key-Saliente button{background:#205686;color:white}
.brand{letter-spacing:4px;font:600 14px Georgia;color:#98672a;margin-bottom:10px}
.clock{text-align:center;font:600 56px monospace;color:#5EEAD4;background:#1F2937;padding:18px;border-radius:18px;margin:6px 0 16px}
</style><div class="brand">CASA DORADA  ·  RESERVACIONES</div>""",unsafe_allow_html=True)

class ConfigError(Exception):
    pass

def settings():
    try:
        section=st.secrets['supabase']
        url=section['url'].strip().rstrip('/')
        key=section['service_role_key'].strip()
    except Exception:
        raise ConfigError("S01 · Revisa [supabase], url y service_role_key en Secrets.") from None
    if not re.fullmatch(r"https://[a-z0-9]+\.supabase\.co",url):
        raise ConfigError("S02 · Usa la URL https://tu-proyecto.supabase.co sin rutas.")
    if not key.startswith(('sb_secret_', 'eyJ')) or not key.isascii() or any(c.isspace() for c in key):
        raise ConfigError("S03 · Revisa la clave secreta de servidor en service_role_key.")
    return url.split('//')[1],key

def rpc(op,**datos):
    if op in ("lista_admin","borrar_admin"):
        if S.get("until",0)<=time.time():
            raise ConfigError("Vuelve a ingresar a administración.")
        datos["admin"]=True
    host,key=settings()
    headers={'apikey':key,'Content-Type':'application/json','Accept':'application/json'}
    if key.startswith("eyJ"):
        headers["Authorization"]="Bearer "+key
    conn=http.client.HTTPSConnection(host,timeout=25)
    try:
        fn="cd_control_llamadas_v1" if op in CONTROL_OPS else "cd_llamadas_api_v1"
        conn.request("POST","/rest/v1/rpc/"+fn,
                     json.dumps(dict(op=op,datos=datos)).encode(),headers)
        resp=conn.getresponse()
        raw=resp.read()
        try:
            body=json.loads(raw)
        except (ValueError,UnicodeError):
            body=None
        if resp.status==401:
            raise ConfigError("C01 · Clave rechazada. Revisa que esté completa y corresponda al mismo proyecto.")
        if resp.status==404 and op in CONTROL_OPS:
            raise ConfigError("Ejecuta mis_llamadas.sql en Supabase para habilitar esta opción.")
        if resp.status==404:
            raise ConfigError("C02 · Revisa la URL, la Data API y la ejecución de conectar_api.sql en ese proyecto.")
        if resp.status==403:
            raise ConfigError("C03 · Acceso denegado. Verifica la clave de servidor y los permisos del SQL.")
        if resp.status!=200 or body is None:
            code=body.get('code','') if isinstance(body,dict) else ''
            tag=code if re.fullmatch(r'[A-Z0-9]{5,9}',str(code)) else ''
            raise ConfigError(f"C04 · Respuesta HTTP {resp.status} {tag}. Comprueba la función SQL y el proyecto.")
        if isinstance(body,dict) and body.get("error"):
            raise ConfigError("La sesión venció o cambió la llamada. Actualiza la página para continuar.")
        return body
    except (OSError,http.client.HTTPException,ValueError):
        raise ConfigError("C05 · No hubo respuesta válida de Supabase. Verifica la red y actualiza antes de repetir la acción.") from None
    finally:
        conn.close()

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()

def duration(sec):
    sec=max(0,int(sec))
    return f"{sec//3600:02}:{sec//60%60:02}:{sec%60:02}"

def switch(token=""):
    S.clear()
    S.write={"id":secrets.token_hex(10),"token":token}
    st.rerun()

def choices(title,items,key,n=3):
    st.markdown("**"+title+"**")
    for i,label in enumerate(items):
        if i%n==0: cols=st.columns(n)
        if cols[i%n].button(label,key=f"{key}_{i}",width="stretch",type="primary" if S.get(key)==label else "secondary"):
            S[key]=label
            st.rerun()
    return S.get(key)

RESPUESTAS=["Contestó","No contestó","Línea ocupada"]
MARCA=" | Se tomó mensaje"

def desglosar(row):
    item=dict(row)
    if item.get("Destino") in ("Grupos","Bodas"):
        item["Destino"]="Grupos y Bodas"
    result=item.get("Resultado") or "Sin registro"
    marked=result.endswith(MARCA)
    result=result.removesuffix(MARCA)
    item["Resultado"]=result
    item["Se tomó mensaje"]="—"
    if item.get("Motivo")==TRANSFER and result in RESPUESTAS:
        item["Se tomó mensaje"]="Sí" if marked else "No"
    return item

def resumen_atencion(df):
    transfers=df[df.Motivo==TRANSFER]
    items=[]
    for dept,group in transfers.groupby("Destino"):
        counts=group.Resultado.value_counts()
        answered,missed,busy=[int(counts.get(r,0)) for r in RESPUESTAS]
        known=answered+missed+busy
        items.append({"Departamento":dept,"Intentos":len(group),"Contestó":answered,
                      "No contestó":missed,"Línea ocupada":busy,"Sin clasificar":len(group)-known,
                      "Mensajes":int(group["Se tomó mensaje"].eq("Sí").sum()),
                      "Atención":f"{answered/known:.1%}" if known else "—"})
    return pd.DataFrame(items)


def login():
    st.header("Iniciar turno")
    st.caption("Selecciona tu nombre para registrar tus llamadas.")
    available=rpc("agentes")
    if not available:st.warning("Conectado. No hay agentes activos visibles.")
    for i,a in enumerate(available):
        if i%2==0: cols=st.columns(2)
        if cols[i%2].button(a["nombre"],width="stretch",key=f"agent{i}"):
            token=secrets.token_urlsafe(32)
            rpc("entrar",token=digest(token),agente=a["id"])


            switch(token)

CONTROL_OPS={"mis_llamadas","mi_duracion","lista_admin","borrar_admin","guardar_ajuste"}
AVISO=10*60
REVISION=15*60

def snapshot(row):
    return dict(inicio=row["inicio"].isoformat(),fin=row["fin"].isoformat() if row["fin"] else None,
                guardada=row.get("motivo") is not None)

def tiempo_real(tag):
    left,right=st.columns(2)
    mins=left.number_input("Minutos",min_value=0,value=0,step=1,key=tag+"_min")
    secs=right.number_input("Segundos",min_value=0,max_value=59,value=0,step=1,key=tag+"_seg")
    return int(mins)*60+int(secs)

def validar_tiempo(value,original):
    if value is None or 0<value<=original:return True
    st.warning("Indica una duración de al menos un segundo que no supere el tiempo registrado.")
    return False

def manage_call(items,admin,token):
    def label(cid):
        r=items[cid]
        when=datetime.fromisoformat(r["Inicio"]).astimezone(TZ)
        length=duration(r["Segundos"]) if r["fin"] else "En curso"
        return f"#{cid} · {when:%d/%m %H:%M:%S} · {r['Agente']} · {r['Tipo']} · {r['Motivo'] or 'Sin clasificar'} · {length}"
    action="Eliminar llamada de prueba" if admin else "Corregir duración"
    with st.expander(action):
        cid=st.selectbox("Selecciona una llamada",list(items),format_func=label,index=None,
                         key="admin_pick" if admin else "my_pick",placeholder="Busca por número, hora o motivo")
        if cid not in items:return
        row=items[cid]
        tag=f"{admin}_{cid}_{row['fin']}_{bool(row['Motivo'])}"
        snapshot_args=dict(id=cid,inicio=row["Inicio"],fin=row["fin"],guardada=row["Motivo"] is not None)
        st.text(label(cid))
        if admin:
            st.warning("El borrado es permanente. Verifica el agente, la hora y el número de llamada.")
            with st.form(tag,clear_on_submit=True,enter_to_submit=False):
                confirm=st.checkbox(f"Confirmo el borrado de la llamada #{cid}")
                pin=st.text_input("Clave especial",type="password",max_chars=64)
                submit=st.form_submit_button("Eliminar definitivamente")
            if not submit:return
            if not confirm or not pin:
                st.warning("Confirma la llamada e ingresa la clave especial.")
                return
            secret=st.secrets.get("DELETE_PASSWORD") or st.secrets.get("supabase",{}).get("DELETE_PASSWORD")
            if not secret:
                st.error("Configura DELETE_PASSWORD en Secrets.")
                return
            valid=secrets.compare_digest(pin.encode(),str(secret).encode())
            status=rpc("borrar_admin",agente=row["agente_id"],valido=valid,**snapshot_args)
            if status=="bloqueado":return st.error("Espera cinco minutos antes de volver a intentar.")
            if status!="ok" or not valid:return st.error("No se eliminó la llamada. Verifica la clave.")
            S["admin_notice"]=f"Llamada #{cid} eliminada."
        else:
            st.caption("Escribe el tiempo real si olvidaste detener el cronómetro. Solo puedes reducir la duración.")
            with st.form(tag,enter_to_submit=False):
                seconds=tiempo_real(tag)
                submit=st.form_submit_button("Guardar corrección",type="primary")
            if not submit:return
            if not validar_tiempo(seconds,row["Segundos"]):return
            if seconds==row["Segundos"]:return st.info("La duración ya coincide.")
            status=rpc("mi_duracion",token=token,segundos=seconds,**snapshot_args)
            if status!="ok":return st.error("No se pudo confirmar la corrección.")
            S["my_notice"]=f"Llamada #{cid} corregida a {duration(seconds)}."
        st.rerun()


def record(agent,key):
    pending=[agent["pendiente"]] if agent.get("pendiente") else []

    if not pending:
        if S.pop("saved",False):st.success("Llamada guardada")
        st.markdown('<div class="clock">00:00:00</div>',unsafe_allow_html=True)
        for col,t in zip(st.columns(2),["Entrante","Saliente"]):
            if col.button("Llamada "+t.lower(),key=t,type="primary" if t=="Entrante" else "secondary",width="stretch"):
                rpc("iniciar",token=key,tipo=t)

                st.rerun()
        return
    row=pending[0].copy()
    for col in ("inicio","fin"):
        if row[col]:row[col]=datetime.fromisoformat(row[col])
    cid=row["id"]
    st.caption("Llamada "+row["tipo"].lower())
    if not row["fin"]:
        @st.fragment(run_every=1)
        def clock():
            if time.time()>=agent["vence"].timestamp():st.rerun()
            running=time.time()-row["inicio"].timestamp()
            elapsed=duration(running)
            st.markdown(f'<div class="clock">{elapsed}</div>',unsafe_allow_html=True)
            if running>=AVISO:
                st.warning("El cronómetro sigue activo. Si ya terminó la llamada, pulsa Finalizar llamada y ajusta la duración.")
        clock()
        # El reloj se actualiza en su propio fragmento. Enviar el teléfono y
        # el clic juntos evita perder el último dígito al finalizar la llamada.
        with st.form(f"en_curso_{cid}",enter_to_submit=False,border=False):
            live_phone=st.text_input("Teléfono del huésped (opcional)",
                                     key=f"en_curso_tel_{cid}",max_chars=20)
            end_call=st.form_submit_button("Finalizar llamada",key="fin",width="stretch")
        if end_call:
            S[str(cid)+"phone"]=live_phone.strip()
            rpc("finalizar",token=key,id=cid)
            st.rerun()
        return
    original=int((row["fin"]-row["inicio"]).total_seconds())
    st.subheader("Duración · "+duration(original))
    review=original>=REVISION
    if review:
        st.warning("La llamada duró 15 minutos o más. Confirma la duración antes de guardarla.")
    mode=st.radio("Duración de la llamada",["Conservar tiempo registrado","Corregir duración"],
                  index=None if review else 0,horizontal=True,key=f"modo_{cid}")
    seconds=tiempo_real(f"ajuste_{cid}") if mode=="Corregir duración" else None
    if seconds and seconds<=original:
        st.caption("Se guardará "+duration(seconds)+" desde el inicio original.")
    prefix=str(cid)
    reason=choices("Motivo de la llamada",MOTIVOS,prefix+"m")
    dept=choices("Departamento de destino",DESTINOS,prefix+"d") if reason==TRANSFER else None
    if reason==TRANSFER:
        outcome=choices("Resultado de la transferencia",RESPUESTAS,prefix+"t")
        if st.checkbox("Se tomó mensaje",key=prefix+"mensaje") and outcome:
            outcome+=MARCA
    else:
        result_options=RESULTADOS+["No interesado"] if reason=="Cotización" else RESULTADOS
        outcome=choices("Resultado",result_options,prefix+"r")
    no_interes_motivo=""
    if reason=="Cotización" and outcome=="No interesado":
        no_interes_motivo=st.text_input("Motivo de no interés (opcional)",key=prefix+"no_interes",max_chars=250)
    with st.container(key="info"+prefix):
        a,b=st.columns(2)
        name=a.text_input("Nombre del huésped",key=prefix+"guest",max_chars=120)
        phone=b.text_input("Teléfono (opcional)",key=prefix+"phone",max_chars=20)
        notes=st.text_area("Comentarios (opcional)",key=prefix+"notes",max_chars=500,height=85,placeholder="Evita incluir datos de pago.")
        if st.button("Guardar llamada",type="primary",width="stretch"):
            if mode is None:
                st.warning("Confirma o corrige la duración.")
                return
            if not validar_tiempo(seconds,original):return
            if not reason or (reason==TRANSFER and not dept):
                st.warning("Selecciona el motivo y, si corresponde, el departamento.")
                return
            if not outcome:
                st.warning("Selecciona el resultado de la llamada.")
                return
            if not name.strip():
                st.warning("Escribe el nombre del huésped.")
                return
            phone_number=re.sub(r"^\s*(?:\+52|0052)\s*", "", phone.strip())
            comments=notes.strip()
            if no_interes_motivo.strip():
                comments=(comments+"\n" if comments else "")+"Motivo de no interés: "+no_interes_motivo.strip()
            extra=dict(segundos=seconds,**snapshot(row)) if seconds is not None else {}
            rpc("guardar_ajuste" if extra else "guardar",token=key,id=cid,**extra,motivo=reason,departamento=dept,resultado=outcome,
                huesped=name.strip(),telefono=phone_number or None,notas=comments or None)

            for suffix in ("m","d","r","t","no_interes"):S.pop(prefix+suffix,None)
            S.saved=True
            st.rerun()


def authorize():
    if S.get("until",0)>time.time():return True
    with st.form("acceso",clear_on_submit=True):
        pwd=st.text_input("Contraseña de administrador",type="password")
        if st.form_submit_button("Acceder"):
            password=st.secrets.get("ADMIN_PASSWORD") or st.secrets.get("supabase",{}).get("ADMIN_PASSWORD")
            if not password:raise ConfigError("S04 · Agrega ADMIN_PASSWORD antes de [supabase] en Secrets.")
            valid=bool(pwd) and secrets.compare_digest(pwd.encode(),str(password).encode())
            status=rpc("acceso",valido=valid)
            if status=="bloqueado":st.warning("Espera cinco minutos para volver a intentar.")
            elif valid and status=="ok":S.until=time.time()+900
            else:st.error("Contraseña incorrecta.")

            if S.get("until",0)>time.time():st.rerun()
    return False

def reports():
    if not authorize():return
    if st.button("Cerrar administración"):
        S.until=0
        st.rerun()
    agents=rpc("todos")
    with st.expander("Administración de agentes"):
        for a in agents:
            x,y=st.columns([2,1])
            x.write(a["nombre"])
            if y.button("Desactivar" if a["activo"] else "Activar",key="edit"+str(a["id"])):
                rpc("activar",agente=a["id"],activo=not a["activo"])

                st.rerun()
        st.caption("Finaliza las llamadas pendientes antes de desactivar un agente.")
        new=st.text_input("Nuevo agente",max_chars=80).strip()
        if st.button("Agregar agente") and new:
            rpc("agregar",nombre=new)
            st.rerun()
    call_list(agents=agents)

def call_list(agents=None,token=None):
    admin=agents is not None
    notice=S.pop("admin_notice" if admin else "my_notice",None)
    if notice:st.success(notice)
    today=datetime.now(TZ).date()
    state="Guardadas"
    who=None
    scope="admin" if admin else "personal"
    cols=st.columns(4 if admin else 2)
    start=cols[0].date_input("Desde",today.replace(day=1),key=scope+"_from")
    end=cols[1].date_input("Hasta",today,key=scope+"_to")
    if admin:
        names={a["nombre"]:a["id"] for a in agents}
        who=names.get(cols[2].selectbox("Agente",["Todos",*names]))
        state=cols[3].selectbox("Estado",["Guardadas","En curso","Pendientes"])
    if not start or not end or start>end:return st.warning("Revisa las fechas.")
    limits=dict(desde=datetime.combine(start,datetime.min.time(),TZ).isoformat(),
                hasta=datetime.combine(end+timedelta(days=1),datetime.min.time(),TZ).isoformat())
    if admin:
        rows=rpc("lista_admin",agente=who,estado=state,**limits)
    else:
        rows=rpc("mis_llamadas",token=token,**limits)
    saved=state=="Guardadas"
    cols=st.columns(3 if saved else 1)
    direction=cols[0].selectbox("Tipo de llamada",["Todas","Entrante","Saliente"],key=scope+"_type")
    reason=destination="Todos"
    if saved:
        reason=cols[1].selectbox("Motivo",["Todos",*MOTIVOS],key=scope+"_reason")
        allowed=reason in ("Todos",TRANSFER)
        value=cols[2].selectbox("Departamento",["Todos",*DESTINOS],disabled=not allowed,key=scope+"_department")
        if allowed:destination=value
    items={r["ID"]:r for r in map(desglosar,rows)
           if (direction=="Todas" or r["Tipo"]==direction)
           and (reason=="Todos" or r["Motivo"]==reason)
           and (destination=="Todos" or r.get("Destino")==destination)}
    if not items:return st.info("No hay llamadas que coincidan con los filtros.")
    df=pd.DataFrame(items.values()).drop(columns=["agente_id","fin"])
    if not admin:df=df.drop(columns=["Huésped","Teléfono","Comentarios"],errors="ignore")
    df["Inicio"]=pd.to_datetime(df.Inicio,utc=True,format="mixed").dt.tz_convert(TZ).dt.tz_localize(None)
    if not saved:
        st.caption("Estas llamadas aún no cuentan para las estadísticas. Elige el día en que comenzaron.")
        st.dataframe(df[["ID","Agente","Inicio","Tipo"]],hide_index=True,width="stretch")
        manage_call(items,admin,token)
        return
    summary=resumen_atencion(df)
    if not summary.empty:
        st.subheader("Atención por departamento")
        st.dataframe(summary,hide_index=True,width="stretch")
        st.caption("Atención = contestadas ÷ intentos con resultado conocido, incluida la línea ocupada. Los registros anteriores sin respuesta explícita quedan sin clasificar. Los mensajes se cuentan por separado.")
    st.subheader("Detalle de llamadas")
    options=sorted(df.Resultado.unique().tolist())
    selected=st.selectbox("Resultado",["Todos",*options])
    if selected!="Todos":
        df=df.loc[df.Resultado==selected].copy()
        st.caption("El filtro de resultado se aplica al detalle y las métricas siguientes. El resumen conserva todos los resultados.")
    df["Duración"]=df.Segundos.map(duration)
    x,y,z=st.columns(3)
    x.metric("Llamadas",len(df))
    y.metric("Tiempo total",duration(df.Segundos.sum()))
    z.metric("Promedio",duration(df.Segundos.mean()))
    st.dataframe(df,hide_index=True)
    manage_call({i:r for i,r in items.items() if selected=="Todos" or r["Resultado"]==selected},admin,token)
    if not admin:return
    data=io.BytesIO()
    with pd.ExcelWriter(data,engine="openpyxl") as writer:
        df.to_excel(writer,index=False,sheet_name="Llamadas",freeze_panes=(1,0))
        if not summary.empty:
            summary.to_excel(writer,index=False,sheet_name="Atención por departamento",freeze_panes=(1,1))
            for col in writer.sheets["Atención por departamento"].columns:
                writer.sheets["Atención por departamento"].column_dimensions[col[0].column_letter].width=19
        sheet=writer.sheets["Llamadas"]
        sheet.auto_filter.ref=sheet.dimensions
        for col in sheet.columns:
            sheet.column_dimensions[col[0].column_letter].width=min(55,max(len(str(c.value)) for c in col)+4)
            for c in col:
                if isinstance(c.value,str):c.data_type="s"
    st.download_button("Descargar Excel",data.getvalue(),f"Llamadas_{direction}_{start}_{end}.xlsx")

def main():
    value=browser(write=S.get("write"),keyname="cd_turno_v1",delay=max(0,int((S.get("expiry",0)-time.time())*1000)+500),key="session")
    if not value:
        st.caption("Iniciando sesión del navegador…")
        if st.button("Probar conexión"):
            rpc("agentes")
            st.success("Conexión correcta. Si la pantalla no cambia, revisa interfaz/index.html y el almacenamiento local.")
        st.stop()
    if value.get("error"):st.error("Habilita el almacenamiento local en este navegador.");st.stop()
    if "write" in S:
        if value["id"]!=S.write["id"]:st.stop()
        del S["write"]
    key=digest(value["token"])
    if S.get("identity")!=key:
        S.identity=key
        S.until=0
    agents=rpc("sesion",token=key) if value["token"] else []
    if agents:agents[0]["vence"]=datetime.fromisoformat(agents[0]["vence"])

    if value["token"] and not agents:switch()
    page=st.sidebar.radio("Casa Dorada",["Registro de llamadas","Mis llamadas","Reportes y administración"])
    if page=="Reportes y administración":
        st.header("Reportes")
        reports()
        return
    S.until=0
    if not agents:login();return
    agent=agents[0]
    if S.get("expiry")!=agent["vence"].timestamp():
        S.expiry=agent["vence"].timestamp()
        st.rerun()
    x,y=st.columns([3,1],vertical_alignment="center")
    x.write("🟢 **"+agent["nombre"]+"** · Turno activo")
    if y.button("Cambiar agente",width="stretch"):
        rpc("salir",token=key)
        switch()
    if page=="Mis llamadas":
        st.header("Mis llamadas")
        if agent.get("pendiente"):
            st.info("Tienes una llamada en curso o pendiente. Vuelve a Registro de llamadas para terminarla.")
        call_list(token=key)
    else:
        record(agent,key)

try:
    settings()
    main()
except ConfigError as exc:
    st.error(str(exc))
