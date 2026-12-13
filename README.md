# Casa Dorada · Registro de llamadas

## Instalación

1. Abre el SQL Editor de tu proyecto de Supabase. Ejecuta instalar.sql completo una vez. Crea el esquema separado cd_llamadas. Conserva las tablas de cotizaciones y transportación.
2. En Supabase abre Connect y copia la URI PostgreSQL del Session pooler (puerto 5432). Sustituye el marcador de contraseña por la contraseña de la base de datos con los caracteres especiales codificados para URL. Usa SSL. No uses la clave anon ni la service_role. Para producción conviene usar un usuario de base de datos limitado a este esquema con permisos de lectura, escritura y uso de secuencias.
3. Sube los archivos descomprimidos a un repositorio privado, conservando interfaz/index.html y .streamlit/config.toml. En Streamlit Community Cloud selecciona app.py y Python 3.12. Restringe el acceso al personal autorizado del hotel.
4. En Secrets de Streamlit introduce estas dos líneas con tus propios valores. Para uso local crea .streamlit/secrets.toml. No subas ese archivo al repositorio.

```toml
DATABASE_URL = "postgresql://USUARIO:CONTRASENA@HOST:5432/postgres?sslmode=require"
ADMIN_PASSWORD = "CAMBIA_ESTE_VALOR"
```

5. Despliega o reinicia la aplicación. Para ejecutarla localmente instala con `python -m pip install -r requirements.txt` y arranca con `python -m streamlit run app.py`.

## Operación

- Cada agente selecciona su nombre sin PIN. Usa un perfil de navegador distinto por agente. Las pestañas del mismo perfil comparten turno. El navegador debe permitir almacenamiento local y conservarlo al cerrar. El servidor valida el vencimiento fijo a las ocho horas.
- Pulsa Entrante o Saliente, luego Finalizar llamada. La hora de finalización queda registrada aunque tardes en clasificar. Si recargas, vuelve a la llamada pendiente. Si vence el turno, selecciona el mismo nombre para recuperarla. Solo hay una pendiente por agente.
- Selecciona el motivo. Una transferencia exige departamento. Resultado, nombre, teléfono y comentarios son opcionales. Pulsa Guardar llamada. No se graba audio. Los datos aún no guardados del formulario pueden perderse al recargar.
- Usa Cambiar agente al compartir equipo. Elegir un nombre no acredita identidad. Cualquier usuario con acceso a la app puede seleccionar otro agente y finalizar su llamada pendiente.
- Abre Reportes y administración en el menú lateral. Filtra por fecha de inicio en horario de Los Cabos y agente. Solo aparecen registros clasificados. El Excel incluye datos personales. Guárdalo en una ubicación privada. El acceso de administrador se valida en cada interacción durante 15 minutos y se cierra al volver al registro. Cierra la administración antes de dejar el equipo. Cinco errores consecutivos bloquean el acceso administrativo durante cinco minutos.
- Antes de usar datos reales prueba desde dos perfiles diferentes, recarga durante una llamada, verifica una transferencia, confirma el filtro por agente y descarga el Excel. Usa una contraseña administrativa larga y exclusiva.
