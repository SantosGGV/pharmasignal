# Imagen para la ejecución del frontend de PharmaSignal.
#
# El contenedor incluye únicamente la capa de presentación. El pipeline de
# ingesta y análisis requiere Spark y varios gigabytes de datos de origen, de
# modo que containerizarlo no aportaría un despliegue utilizable. La interfaz,
# en cambio, solo lee tablas Delta ya materializadas mediante una biblioteca
# ligera, sin necesidad de motor distribuido.
FROM python:3.12-slim

LABEL org.opencontainers.image.title="PharmaSignal"
LABEL org.opencontainers.image.description="Deteccion de senales de farmacovigilancia sobre FAERS"

WORKDIR /app

# Solo las dependencias que la interfaz utiliza realmente. Se fijan las
# versiones para que la imagen sea reproducible.
# Desde la 0.7 salen de requirements-interfaz.txt, que fija también las
# transitivas con las mismas versiones que requirements.txt.
COPY requirements-interfaz.txt /tmp/requirements-interfaz.txt
RUN pip install --no-cache-dir -r /tmp/requirements-interfaz.txt && \
    rm /tmp/requirements-interfaz.txt

# Codigo de la aplicacion.
COPY src/app/ /app/src/app/

# Configuracion comun de rutas y umbrales. config.py toma como base la raiz
# del repositorio, que dentro de la imagen es /app.
COPY config.toml /app/config.toml
COPY src/__init__.py src/config.py src/sello.py /app/src/

# Configuracion de tema de la interfaz. Sin este fichero Streamlit aplica su
# paleta por defecto, con el color primario en rojo.
COPY .streamlit/ /app/.streamlit/

# Licencia y avisos de terceros: quien recibe la imagen recibe tambien su texto.
COPY LICENSE THIRD_PARTY_NOTICES.md /app/

# Datos de demostracion. El archivo se genera con docker/preparar_demo.sh y
# contiene las tablas de resultados necesarias para que la interfaz muestre
# contenido sin ejecutar previamente el pipeline.
# El paquete se descarga desde el repositorio en lugar de copiarse del contexto
# de construccion. De este modo la imagen puede construirse a partir de un clon
# del repositorio, sin necesidad de haber ejecutado antes el pipeline para
# generar las tablas.
# datos-demo-v3 lleva las tablas selladas (0.4) y la tabla de ejecuciones;
# datos-demo-v2, la estructura por capas (0.11) sin sello, y datos-demo, la
# vieja, la imagen de v1.0-tfb. Ninguna de las anteriores se toca.
ARG URL_DATOS=https://github.com/SantosGGV/pharmasignal/releases/download/datos-demo-v3/pharmasignal-datos-demo.tar.gz

RUN apt-get update && apt-get install -y --no-install-recommends curl && \
    rm -rf /var/lib/apt/lists/* && \
    curl -fsSL "$URL_DATOS" -o /tmp/datos.tar.gz && \
    tar xzf /tmp/datos.tar.gz -C /app && \
    rm /tmp/datos.tar.gz && \
    apt-get purge -y curl && apt-get autoremove -y

EXPOSE 8501

# La comprobacion de estado permite que un orquestador detecte si la
# aplicacion ha dejado de responder.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')" || exit 1

CMD ["streamlit", "run", "src/app/streamlit_app.py", \
     "--server.address=0.0.0.0", "--server.port=8501", \
     "--server.headless=true"]
