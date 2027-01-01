<p align="center">
  <img src="docs/branding/logo.png" width="104" alt="MoneyHelper logo" />
</p>

<h1 align="center">MoneyHelper</h1>

<p align="center">
  <strong>Departamento financiero con IA, local-first.</strong><br/>
  Una frase de entrada, libros auditables de salida.
</p>

<p align="center">
  <a href="https://github.com/badhope/moneyhelper/releases"><img src="https://img.shields.io/badge/version-4.28.0-0a7b68" alt="Version 4.28.0" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-22a06b" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/self--hosted-local--first-0a7b68" alt="Autoalojado · local-first" />
  <img src="https://img.shields.io/badge/MCP-ready-f0a020" alt="MCP ready" />
</p>

<p align="center">
  <a href="README.md">English</a> ·
  <a href="README.zh.md">简体中文</a> ·
  <a href="README.ja.md">日本語</a> ·
  <a href="README.ko.md">한국어</a> ·
  <a href="README.es.md">Español</a>
</p>

<p align="center">
  <img src="docs/branding/demo.gif" width="860" alt="Demo de MoneyHelper: resumen, paleta de comandos, vista previa de importación XLSX" />
  <br/>
  <em>Aplicación real, navegador real: resumen → paleta de comandos → vista previa de importación XLSX.</em>
</p>

---

## Por qué MoneyHelper

La mayoría de las herramientas de «finanzas con IA» piden al modelo que invente los números. Finanzas es precisamente donde eso no se puede permitir.

MoneyHelper invierte el reparto: **un motor de cálculo determinista produce cada número y el modelo solo redacta la respuesta.** Si faltan datos, la API devuelve `null` con un motivo en lugar de una cifra que solo parece razonable. Cada número lleva trazabilidad: qué herramienta, qué argumentos y qué ruta de código lo generaron.

| | |
|---|---|
| **Finanzas personales, una frase a la vez** | `almuerzo 45, taxi 28` son dos asientos, no uno. Importa WeChat Pay / Alipay / CSV bancario / Excel (`.xlsx`) / extractos PDF / facturas (incluido OFD) y gestiona posiciones, TWR / XIRR / máxima caída, metas, deudas, suscripciones, presupuestos y backtests en el mismo libro. |
| **Un ERP de empresa de verdad** | Multi-tenant, libro mayor por partida doble, periodos, asientos, balance de comprobación; compra → recepción → cuenta a pagar → conciliación de tres vías → pago; facturas de venta con multimoneda y diferencias de cambio; conciliación bancaria, presupuestos y planes de tesorería, consolidación de gestión, hoja fiscal y cierre mensual. |
| **Automatización con recibos** | Cierre mensual programado, importaciones recurrentes, escaneo de anomalías y resumen matinal. Los flujos registran cada paso; los fallos van a una cola de letra muerta con reejecución; la cadena hash de auditoría guarda quién cambió qué; las escrituras exigen confirmación humana. |
| **Local-first y listo para agentes** | SQLite vive en tu máquina: sin cuenta, sin telemetría, sin ida y vuelta a la nube. Control remoto desde el móvil, copias/restauración, MCP para Claude / Codex / cualquier cliente MCP y barreras de administrador en prompts, herramientas y shell. |

<p align="center">
  <img src="docs/branding/overview.png" width="100%" alt="Resumen: patrimonio neto, riesgo de concentración, acciones prioritarias y ajuste de activos" />
</p>
<p align="center">
  <img src="docs/branding/import.png" width="49%" alt="Vista previa de importación XLSX" />
  <img src="docs/branding/command-palette.png" width="49%" alt="Paleta de comandos con navegación por teclado" />
</p>
<p align="center">
  <img src="docs/branding/procurement.png" width="49%" alt="Compras y cuentas a pagar con conciliación de tres vías" />
  <img src="docs/branding/month-end.png" width="49%" alt="Lista de cierre mensual con progreso compartido en servidor" />
</p>

---

## Qué incluye

- **Finanzas personales** — registro en una frase, importación CSV / Excel (`.xlsx`) / PDF / OFD, analítica de cartera (TWR, XIRR, máxima caída, comparación con índice), respaldo de cotizaciones multi-fuente, reequilibrio y backtests, candidatos de ajuste de activos, metas, deudas, suscripciones y presupuestos por sobres.
- **ERP empresarial** — libro mayor, gastos con solicitante ≠ aprobador, compras y conciliación de tres vías, facturas / notas de crédito / facturación recurrente, multimoneda y revaluación, conciliación bancaria, presupuesto y plan de caja, consolidación de gestión, impuestos (IVA / sociedades / renta / nómina) con parámetros YAML versionados y evaluación DAG, paquetes de entrega externos, cierre mensual compartido.
- **IA y automatización** — supervisor LangGraph, registro de herramientas deterministas con trazabilidad, servidor MCP, flujos programados, cola de letra muerta con reejecución, eventos OpenLineage, observabilidad de llamadas/coste/latencia del LLM y exportación de evaluación promptfoo.
- **Base de calidad 4.28.0** — backend **2328 passed**, frontend **289 passed** en 49 archivos, `tsc` sin errores, build de producción correcto, E2E en navegador real (todas las páginas + XLSX / paleta / cierre mensual), ruff limpio, `pip-audit` / `npm audit` 0 vulnerabilidades conocidas, **561** operaciones OpenAPI.

**Fuera de alcance a propósito:** no opera en vivo, no presenta impuestos ni ejecuta pagos, no emite opinión de auditoría legal, no vende pronósticos como hechos y no falla en silencio. Consulta [docs/FUNCTION-AUDIT-4.16.46.md](docs/FUNCTION-AUDIT-4.16.46.md).

---

## Pruébalo en 60 segundos

```bash
# Docker — http://localhost:8787
docker compose up -d

# Desde el código (Python 3.10+, Node 20.19+) — http://localhost:8788
scripts/dev.sh --prod

# CLI
pip install -e .
moneyhelper add "almuerzo 45 taxi 28"
```

Los paquetes de escritorio (Linux `.deb` / AppImage, Windows NSIS, macOS `.app`) están en **[Releases](https://github.com/badhope/moneyhelper/releases)**. Los datos viven en un SQLite local: sin cuenta ni telemetría.

```bash
# Compruébalo tú mismo
bash scripts/verify-all.sh                 # guardas estáticas + backend + frontend + build
bash scripts/verify-all.sh --with-e2e      # + Playwright: todas las páginas y ajustes
```

---

## Arquitectura

```mermaid
flowchart LR
  UI[React + Vite] --> API[FastAPI]
  API --> CALC[calculations<br/>funciones puras]
  API --> DB[(SQLite)]
  API --> AGENT[Supervisor LangGraph]
  AGENT --> TOOLS[Registro de herramientas]
  TOOLS --> CALC
  AGENT --> LLM[LiteLLM<br/>OpenAI / Anthropic / DeepSeek / Qwen]
  API --> MCP[Servidor MCP]
  MCP --> CALC
```

```
backend/app/
  calculations/    motor determinista — sin I/O, testeable aislado
  routes/          capa HTTP: solo limpieza y ensamblado de parámetros
  db/              acceso SQLite por dominio, migraciones, instantáneas de deshacer
  import_parsers/  decodificadores WeChat / Alipay / CSV / XLSX / PDF / OFD
  agents/          supervisor + contabilidad + cartera + investigación
moneyhelper/       fachadas estables (core / server / cli / mcp)
frontend/src/      interfaz React con carga diferida por sección
```

Más: [Arquitectura](docs/architecture.md) · [Mapa de módulos](docs/module-map.md) · [Guía MCP](docs/mcp-guide.md) · [CLI](docs/cli.md) · [Despliegue](docs/DEPLOY.en.md) · [Changelog](CHANGELOG.md)

---

## Documentación

| | |
|---|---|
| [docs/index.md](docs/index.md) | Mapa de documentación |
| [docs/DEVELOPMENT.en.md](docs/DEVELOPMENT.en.md) | Desarrollo local |
| [docs/DEPLOY.en.md](docs/DEPLOY.en.md) | Despliegue y configuración |
| [CHANGELOG.md](CHANGELOG.md) | Notas de 4.28.0 |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Cómo contribuir |
| [SECURITY.md](SECURITY.md) | Política de seguridad |

**Otros idiomas:** [English](README.md) · [简体中文](README.zh.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md)

MIT License · hecho para quien quiere que sus números cuadren.
