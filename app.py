from pathlib import Path
import time, secrets, hashlib, io
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import streamlit as st
import streamlit.components.v1 as components
import psycopg
from psycopg.rows import dict_row
import pandas as pd

st.set_page_config(page_title="Llamadas · Casa Dorada",page_icon="☎",layout="centered")
S=st.session_state
TZ=ZoneInfo("America/Mazatlan")
TRANSFER="Transferencia a otro departamento"
MOTIVOS=["Cotización","Reservación","Seguimiento","Modificación","Cancelación","Transportación","All Inclusive","Upgrade","Información general",TRANSFER,"Queja","Otro"]
DESTINOS=["Spa","Recepción","Concierge","Member Services","Actividades"]
RESULTADOS=["Venta concretada","Cotización enviada","Seguimiento","Resuelto","Sin respuesta","Venta perdida","Transferida"]
browser=components.declare_component("cd_sesion",path=str(Path(__file__).parent/"interfaz"))
st.markdown("""<style>
.block-container{padding-top:3rem;max-width:950px}
.stButton button{min-height:64px;border-radius:14px;border-color:#a7c4c2}
.stButton button p{font-weight:600;font-size:16px}
.st-key-fin button{background:#ab3744!important;border:0;color:white!important}
.st-key-Saliente button{background:#205686;color:white}
.brand{letter-spacing:4px;font:600 14px Georgia;color:#98672a;margin-bottom:10px}
.clock{text-align:center;font:600 56px monospace;color:#113f48;background:#eef6f4;padding:18px;border-radius:18px;margin:6px 0 16px}
</style><div class="brand">CASA DORADA  ·  RESERVACIONES</div>""",unsafe_allow_html=True)

class ConfigError(Exception):
    pass

def connection_settings():
    from psycopg.conninfo import conninfo_to_dict
    try:
        uri=st.secrets.get("DATABASE_URL","")
        password=st.secrets.get("DB_PASSWORD",None)
    except Exception:
        raise ConfigError("S01 · Revisa que Secrets esté guardado y tenga formato TOML válido.") from None
    if not isinstance(uri,str) or not uri.strip():
        raise ConfigError("S02 · Falta DATABASE_URL en el nivel principal de Secrets.")
    uri=uri.strip()
    if not uri.startswith(("postgresql://","postgres://")) or any(c.isspace() for c in uri) or uri.count("@")!=1 or "#" in uri:
        raise ConfigError("S03 · Revisa la URI PostgreSQL. Si hay símbolos en la contraseña, usa DB_PASSWORD por separado y quita la contraseña de la URI.")
    try:
        cfg=conninfo_to_dict(uri)
    except (psycopg.Error,ValueError,UnicodeError):
        raise ConfigError("S03 · URI inválida. Copia de nuevo la URI de Session pooler, puerto 5432.") from None
    if not all(cfg.get(k) for k in ("host","user","dbname")):
        raise ConfigError("S04 · Faltan servidor, usuario o nombre de base en DATABASE_URL.")
    if password is not None:
        if not isinstance(password,str) or not password:
            raise ConfigError("S05 · DB_PASSWORD debe ser un texto entre comillas.")
        cfg["password"]=password
    if not cfg.get("password") or cfg["password"].upper().startswith("[YOUR-"):
        raise ConfigError("S05 · Falta la contraseña de la base de datos. Revisa DB_PASSWORD o DATABASE_URL.")
    cfg.setdefault("sslmode","require")
    cfg["connect_timeout"]=8
    return cfg

def db():
    return psycopg.connect(**connection_settings(),row_factory=dict_row,prepare_threshold=None)

def diagnostic(exc):
    if isinstance(exc,ConfigError):
        return str(exc)
    if isinstance(exc,KeyError):
        return "S06 · Revisa ADMIN_PASSWORD en Secrets." if exc.args==("ADMIN_PASSWORD",) else "A01 · Falta un dato en la aplicación."
    code=getattr(exc,"sqlstate",None)
    msg=str(exc).lower()
    if code in ("42P01","3F000","42703"):
        return "T01 · Falta una tabla, esquema o columna. Verifica cd_llamadas en el proyecto conectado."
    if code=="42501":
        return "P01 · Permisos insuficientes. Revisa el usuario de conexión, los permisos y las políticas RLS."
    if "tenant or user not found" in msg:
        return "C01 · El pooler no reconoce el proyecto o usuario. Vuelve a copiar el usuario y el host juntos desde Connect."
    if code=="28P01" or "password authentication failed" in msg or "wrong password" in msg:
        return "C02 · Autenticación rechazada. Verifica la contraseña de PostgreSQL y el usuario de ese proyecto."
    if "translate host" in msg or "resolve" in msg or "name or service" in msg:
        return "C03 · No se pudo localizar el servidor. Revisa el host de Session pooler."
    if code=="53300" or "max client" in msg or "too many connections" in msg:
        return "C04 · Límite de conexiones alcanzado. Revisa el pooler."
    if "timeout" in msg or "timed out" in msg or "unreachable" in msg or "refused" in msg:
        return "C05 · Sin respuesta del servidor. Revisa el estado del proyecto, la red y Session pooler en puerto 5432."
    if "ssl" in msg or "certificate" in msg:
        return "C06 · Error de conexión segura. Verifica host, puerto y SSL."
    if code and code.isalnum() and len(code)==5:
        return "D01 · PostgreSQL devolvió SQLSTATE "+code
    return "D02 · Falló la conexión o consulta. Verifica el proyecto, el usuario y el puerto del pooler."

def query(sql,*args):
    with db() as conn:
        cur=conn.execute(sql,args)
        return cur.fetchall() if cur.description else []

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

def login():
    st.header("Iniciar turno")
    st.caption("Selecciona tu nombre para registrar tus llamadas.")
    available=query("select * from cd_llamadas.agentes where activo order by id")
    if not available:
        st.warning("T02 · Conexión establecida, pero no hay agentes visibles. Revisa agentes activos y permisos RLS.")
    for i,a in enumerate(available):
        if i%2==0: cols=st.columns(2)
        if cols[i%2].button(a["nombre"],width="stretch",key=f"agent{i}"):
            token=secrets.token_urlsafe(32)
            with db() as conn:
                conn.execute("delete from cd_llamadas.turnos where vence<=now()")
                conn.execute("insert into cd_llamadas.turnos values(%s,%s,now()+interval '8 hours')",(digest(token),a["id"]))
            switch(token)

def record(agent,key):
    aid=agent["id"]
    pending=query("select * from cd_llamadas.llamadas where agente=%s and motivo is null",aid)
    if not pending:
        if S.pop("saved",False):st.success("Llamada guardada")
        st.markdown('<div class="clock">00:00:00</div>',unsafe_allow_html=True)
        for col,t in zip(st.columns(2),["Entrante","Saliente"]):
            if col.button("Llamada "+t.lower(),key=t,type="primary" if t=="Entrante" else "secondary",width="stretch"):
                query("""insert into cd_llamadas.llamadas(agente,turno,tipo)
                select agente,token,%s from cd_llamadas.turnos where token=%s and vence>now() on conflict do nothing""",t,key)
                st.rerun()
        return
    row=pending[0]
    cid=row["id"]
    st.caption("Llamada "+row["tipo"].lower())
    if not row["fin"]:
        @st.fragment(run_every=1)
        def clock():
            if time.time()>=agent["vence"].timestamp():st.rerun()
            elapsed=duration(time.time()-row["inicio"].timestamp())
            st.markdown(f'<div class="clock">{elapsed}</div>',unsafe_allow_html=True)
        clock()
        if st.button("Finalizar llamada",key="fin",width="stretch"):
            query("update cd_llamadas.llamadas set fin=clock_timestamp() where id=%s and agente=%s and fin is null",cid,aid)
            st.rerun()
        return
    st.subheader("Duración · "+duration((row["fin"]-row["inicio"]).total_seconds()))
    prefix=str(cid)
    reason=choices("Motivo de la llamada",MOTIVOS,prefix+"m")
    dept=choices("Departamento de destino",DESTINOS,prefix+"d") if reason==TRANSFER else None
    outcome=choices("Resultado",RESULTADOS,prefix+"r")
    with st.container(key="info"+prefix):
        a,b=st.columns(2)
        name=a.text_input("Nombre del huésped (opcional)",key=prefix+"guest",max_chars=120)
        phone=b.text_input("Teléfono (opcional)",key=prefix+"phone",max_chars=35,placeholder="+52 …")
        notes=st.text_area("Comentarios (opcional)",key=prefix+"notes",max_chars=500,height=85,placeholder="Evita incluir datos de pago.")
        if st.button("Guardar llamada",type="primary",width="stretch"):
            if not reason or (reason==TRANSFER and not dept):
                st.warning("Selecciona el motivo y, si corresponde, el departamento.")
                return
            query("""update cd_llamadas.llamadas set motivo=%s,departamento=%s,resultado=%s,huesped=%s,telefono=%s,notas=%s
            where id=%s and agente=%s and fin is not null and motivo is null""",reason,dept,outcome,name.strip() or None,phone.strip() or None,notes.strip() or None,cid,aid)
            for suffix in "mdr":S.pop(prefix+suffix,None)
            S.saved=True
            st.rerun()

def authorize():
    if S.get("until",0)>time.time():return True
    with st.form("acceso",clear_on_submit=True):
        pwd=st.text_input("Contraseña de administrador",type="password")
        if st.form_submit_button("Acceder"):
            with db() as conn:
                state=conn.execute("select fallos,hasta>now() as bloqueo from cd_llamadas.acceso where id=1 for update").fetchone()
                if state["bloqueo"]:st.warning("Acceso bloqueado temporalmente. Espera cinco minutos.")
                elif pwd and secrets.compare_digest(pwd.encode(),str(st.secrets["ADMIN_PASSWORD"]).encode()):
                    conn.execute("update cd_llamadas.acceso set fallos=0,hasta=null where id=1")
                    S.until=time.time()+900
                else:
                    conn.execute("""update cd_llamadas.acceso set fallos=mod(fallos+1,5),
                    hasta=case when fallos>=4 then now()+interval '5 minutes' end where id=1""")
                    st.error("Contraseña incorrecta.")
            if S.get("until",0)>time.time():st.rerun()
    return False

def reports():
    if not authorize():return
    if st.button("Cerrar administración"):
        S.until=0
        st.rerun()
    agents=query("select * from cd_llamadas.agentes order by id")
    with st.expander("Administración de agentes"):
        for a in agents:
            x,y=st.columns([2,1])
            x.write(a["nombre"])
            if y.button("Desactivar" if a["activo"] else "Activar",key="edit"+str(a["id"])):
                query("""update cd_llamadas.agentes set activo=not activo where id=%s and not exists
                (select 1 from cd_llamadas.llamadas where agente=%s and motivo is null)""",a["id"],a["id"])
                st.rerun()
        st.caption("Finaliza las llamadas pendientes antes de desactivar un agente.")
        new=st.text_input("Nuevo agente",max_chars=80).strip()
        if st.button("Agregar agente") and new:
            query("insert into cd_llamadas.agentes(nombre) values(%s) on conflict do nothing",new)
            st.rerun()
    today=datetime.now(TZ).date()
    x,y,z=st.columns(3)
    start=x.date_input("Desde",today.replace(day=1))
    end=y.date_input("Hasta",today)
    who=z.selectbox("Agente",["Todos"]+[a["nombre"] for a in agents])
    if start>end:return st.warning("Revisa las fechas.")
    rows=query("""select a.nombre as "Agente",l.inicio as "Inicio",floor(extract(epoch from fin-inicio))::int as "Segundos",
    tipo as "Tipo",motivo as "Motivo",departamento as "Destino",resultado as "Resultado",huesped as "Huésped",
    telefono as "Teléfono",notas as "Comentarios" from cd_llamadas.llamadas l join cd_llamadas.agentes a on a.id=l.agente
    where motivo is not null and inicio>=%s and inicio<%s order by inicio desc""",
    datetime.combine(start,datetime.min.time(),TZ),datetime.combine(end+timedelta(days=1),datetime.min.time(),TZ))
    df=pd.DataFrame([r for r in rows if who=="Todos" or r["Agente"]==who])
    if df.empty:return st.info("Sin llamadas guardadas en este periodo.")
    df["Inicio"]=pd.to_datetime(df.Inicio,utc=True).dt.tz_convert(TZ).dt.tz_localize(None)
    df["Duración"]=df.Segundos.map(duration)
    x,y,z=st.columns(3)
    x.metric("Llamadas",len(df))
    y.metric("Tiempo total",duration(df.Segundos.sum()))
    z.metric("Promedio",duration(df.Segundos.mean()))
    st.bar_chart(df.groupby("Agente").size().rename("Llamadas"),color="#14756C")
    st.dataframe(df,hide_index=True)
    data=io.BytesIO()
    with pd.ExcelWriter(data,engine="openpyxl") as writer:
        df.to_excel(writer,index=False,sheet_name="Llamadas",freeze_panes=(1,0))
        sheet=writer.sheets["Llamadas"]
        sheet.auto_filter.ref=sheet.dimensions
        for col in sheet.columns:
            sheet.column_dimensions[col[0].column_letter].width=min(55,max(len(str(c.value)) for c in col)+4)
            for c in col:
                if isinstance(c.value,str):c.data_type="s"
    st.download_button("Descargar Excel",data.getvalue(),f"Llamadas_{start}_{end}.xlsx")

def main():
    value=browser(write=S.get("write"),keyname="cd_turno_v1",delay=max(0,int((S.get("expiry",0)-time.time())*1000)+500),key="session")
    if not value:
        st.caption("Iniciando sesión del navegador… Si este mensaje permanece, revisa interfaz/index.html y permite el almacenamiento local.")
        if st.button("Comprobar conexión"):
            query("select id from cd_llamadas.agentes limit 1")
            st.success("Conexión y lectura correctas. Revisa la sesión del navegador.")
        st.stop()
    if value.get("error"):st.error("Habilita el almacenamiento local en este navegador.");st.stop()
    if "write" in S:
        if value["id"]!=S.write["id"]:st.stop()
        del S["write"]
    key=digest(value["token"])
    if S.get("identity")!=key:
        S.identity=key
        S.until=0
    agents=query("""select a.*,t.vence from cd_llamadas.turnos t join cd_llamadas.agentes a on a.id=t.agente
    where t.token=%s and t.vence>now() and a.activo""",key) if value["token"] else []
    if value["token"] and not agents:switch()
    page=st.sidebar.radio("Casa Dorada",["Registro de llamadas","Reportes y administración"])
    if page!="Registro de llamadas":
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
        query("delete from cd_llamadas.turnos where token=%s",key)
        switch()
    record(agent,key)

try:main()
except (ConfigError,psycopg.Error,KeyError,FileNotFoundError) as exc:
    message=diagnostic(exc)
    print("Registro de llamadas | "+message,flush=True)
    st.error(message)
