# Guía de Configuración del Entorno y Ejecución del Seed

Este documento describe los pasos necesarios para configurar el entorno virtual con **Python 3.11** utilizando `uv` y poblar la base de datos del proyecto mediante el módulo `backend.seed`.

---

## Requisitos Previos

* Sistema operativo Linux o **WSL2** (Ubuntu).
* Acceso a internet para descargar `uv`, los binarios de Python y las dependencias del proyecto.
* Tener configuradas las variables de entorno necesarias (por ejemplo, en un archivo `.env` en la raíz del proyecto, si aplica).

---

## 1. Instalación de `uv` y Python 3.11

Para evitar problemas de conexión o bloqueos con repositorios PPA externos (`deadsnakes`), el proyecto utiliza **`uv`** para gestionar tanto la versión de Python como las dependencias de forma rápida y aislada.

1. **Instalar `uv`:**
   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   export PATH="$HOME/.local/bin:$PATH"
   ```

2. **Instalar Python 3.11:**
   ```bash
   uv python install 3.11
   ```

---

## 2. Creación del Entorno Virtual e Instalación de Dependencias

Desde la carpeta raíz del proyecto (`hackathon_infra_futuro/`):

1. **Crear el entorno virtual `.venv` con Python 3.11:**
   ```bash
   uv venv --python 3.11
   ```

2. **Activar el entorno virtual:**
   ```bash
   source .venv/bin/activate
   ```
   > **Nota:** Sabrás que está activo cuando veas `(.venv)` al inicio de la línea de comandos.

3. **Instalar las dependencias del proyecto:**
   ```bash
   uv pip install -r requirements.txt
   ```

---

## 3. Ejecución del Seed (`backend.seed`)

Con el entorno virtual activado (`(.venv)`) y ubicado en la raíz del repositorio, ejecuta:

```bash
python -m backend.seed
```

### Verificación
* El script se ejecutará sin errores de importación ni de versión de Python.
* Los datos iniciales quedarán cargados en la base de datos configurada para el backend.

---

## Resumen de Comandos Rápidos (Uso Diario)

Si ya tienes el entorno configurado y solo necesitas volver a correr el seed más adelante:

```bash
cd ~/hackathon_infra_futuro
source .venv/bin/activate
python -m backend.seed
```