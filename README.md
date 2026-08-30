# Portfolio Drift Monitor

**[Ver demo en vivo →](https://portfolio-drift-monitor.onrender.com/)**
(hosting gratuito: la primera carga tras un rato sin visitas puede tardar
30-60s en despertar el servidor)

**Panel de supervision para un asesor de banca privada**: no construye una
cartera para un cliente (eso ya lo hace el proyecto hermano
[PathFolio](https://github.com/andregomezzenteno-sudo/pathfolio)) sino que
vigila, a lo largo del tiempo y para muchos clientes a la vez, si la cartera
real de cada uno se ha desviado de lo que su perfil de riesgo dice que
deberia ser.

## Por que existe, y por que no es un tercer proyecto de "detecto acciones baratas"

Un backtester y un cuestionario de asignacion ya cubren construccion de
cartera y validacion de estrategia. Lo que faltaba, y lo que ni PathFolio ni
`trading-backtester` tocan, es persistencia real: ninguno de los dos usa base
de datos porque los dos son deliberadamente 100% cliente. Este proyecto
existe para llenar ese hueco con un problema donde SQL de verdad hace falta
-- vigilar muchas carteras en el tiempo -- en vez de forzar un tercer
visualizador de mercados que hubiera duplicado lo que el donut de PathFolio
ya resuelve.

**No es un selector de acciones ni predice nada.** Es, literalmente, una
tabla de reglas que compara "donde deberia estar el dinero" contra "donde
esta" y avisa cuando la diferencia pasa un umbral -- el mismo principio
determinista y auditable que PathFolio, aplicado a vigilancia en vez de a
construccion.

## Como se conecta con PathFolio (de verdad, no de nombre)

[`risk_curve.json`](risk_curve.json) es una copia literal, punto por punto,
de `riskCurve` en el `allocations.json` de PathFolio: la misma curva que
decide "para este perfil de riesgo, cuanto va en renta variable/bonos/
efectivo". Este proyecto no importa el codigo de PathFolio -- son repos
independientes con ciclos de vida propios -- pero usa el mismo objetivo, asi
que si PathFolio calculase la cartera de un cliente nuevo, seria exactamente
la que este panel usa como referencia para medir su desviacion. Un proyecto
decide el objetivo; el otro vigila si se cumple. Es la misma division de
responsabilidades que tendria un banco real entre una herramienta de
onboarding y un sistema de supervision de carteras.

## Que se ve

- **AUM agregado por perfil de riesgo** -- patrimonio total y numero de
  clientes por tramo (conservador/moderado/arriesgado).
- **Rachas de desviacion persistente** -- que clientes llevan varios periodos
  seguidos fuera de banda justo hasta hoy (no una desviacion puntual ya
  corregida).
- **Alertas de concentracion** -- posiciones individuales que pesan mas de un
  25% de la cuenta.
- **Desviacion actual por cliente** -- objetivo vs. real, clase de activo por
  clase de activo, en el ultimo snapshot de cada uno.

## El SQL que hace el trabajo de verdad

Las cuatro vistas viven en [`app/queries.py`](app/queries.py) como SQL
legible, sin ORM que lo esconda. La mas interesante es la de rachas
persistentes: para cada cliente y clase de activo, cuantos snapshots
**consecutivos** ha estado fuera de objetivo hasta el mas reciente. Es la
tecnica clasica "gaps and islands": dos numeraciones de fila -- una global
por fecha y otra dentro del grupo de `is_drifted` -- dan una resta constante
mientras la racha no se interrumpe, asi que agrupar por esa resta aisla cada
racha:

```sql
ROW_NUMBER() OVER (PARTITION BY client_id, asset_class ORDER BY snapshot_date) AS rn_all,
ROW_NUMBER() OVER (PARTITION BY client_id, asset_class, is_drifted ORDER BY snapshot_date) AS rn_within_flag
-- (rn_all - rn_within_flag) es constante dentro de cada racha
```

La alerta de concentracion usa otra funcion de ventana en vez de dos pasadas
por los datos: `100.0 * market_value / SUM(market_value) OVER (PARTITION BY
snapshot_id)` calcula el peso relativo de cada posicion en la misma
consulta que las trae.

**Por que el drift se calcula en Python y no en SQL**: la curva de riesgo
(`app/engine.py`) es la misma pieza que en PathFolio decide "que numero le
toca a este perfil", y ahi vive **una sola vez**, probada con `pytest` sin
tocar la base de datos. Reescribir esa interpolacion en SQL para poder
comparar en la misma consulta habria duplicado la logica en dos sitios que
se podrian desincronizar -- justo el problema que PathFolio evito guardando
sus pesos en un unico JSON. En su lugar, el drift se decide una vez por
snapshot (en `scripts/seed.py`, llamando a `compute_drift()`) y se persiste
en `snapshot_drift_flags`; el SQL analitico corre despues, rapido, sobre ese
hecho ya calculado.

## Datos: que es real y que es sintetico

- **Los 40 clientes son sinteticos.** Sin datos reales, sin conexion a
  ningun banco -- misma "Fase 1" honesta que declara PathFolio.
- **El historico de precios es real si hay `TWELVE_DATA_API_KEY`** (la misma
  API de capa gratuita que ya usan PathFolio y `trading-backtester`). Sin
  clave, `scripts/seed.py` genera una serie sintetica con semilla fija y lo
  dice por consola y en el nombre del fichero de cache -- nunca se presenta
  un dato inventado como si fuera real.
- **El drift observado viene de movimiento de mercado real (o realista),
  no de trampa.** Cada posicion se fija en unidades en el momento del alta y
  su valor en cada snapshot es `unidades * precio de ese dia` -- el mismo
  modelo de "trackear unidades, no pesos" que `simulatePortfolio()` en
  PathFolio, adoptado alli precisamente porque sumar rentabilidades
  ponderadas con peso constante asume un rebalanceo diario que nadie hace.
  Aqui, ademas, no se rebalancea nunca tras el alta -- es la forma mas simple
  de que el drift ocurra de verdad en vez de ser forzado a mano.
- **Umbrales documentados como ilustrativos**, no como estandar regulatorio:
  10 puntos porcentuales para drift, 25% de la cuenta para concentracion
  (`risk_curve.json`).

## Por que este proyecto SI puede guardar su API key sin un proxy

PathFolio necesita un Cloudflare Worker delante de Twelve Data porque es un
sitio 100% estatico: sin backend, no hay donde esconder una clave. Este
proyecto tiene un backend real (FastAPI), asi que la clave vive en una
variable de entorno del lado del servidor sin necesitar ninguna pieza
adicional -- una diferencia de arquitectura que vale la pena poder explicar,
no una casualidad.

## Arquitectura

- **`app/engine.py`** -- interpolacion de la curva de riesgo, calculo de
  drift y de concentracion. Puro, sin base de datos, con tests en
  `tests/test_engine.py`.
- **`app/db.py`** -- conexion SQLAlchemy. SQLite local por defecto (cero
  instalacion); `DATABASE_URL` a Postgres para produccion. El SQL de este
  proyecto se escribe en un subconjunto que corre igual en los dos motores.
- **`app/queries.py`** -- las cuatro consultas del panel, en SQL crudo y
  legible.
- **`app/main.py`** -- API FastAPI que expone esas cuatro consultas y sirve
  el frontend estatico.
- **`scripts/seed.py`** -- genera clientes sinteticos, descarga o simula
  precios, construye snapshots mensuales y calcula el drift de cada uno.
- **`static/`** -- frontend sin build step (mismo principio que PathFolio y
  `trading-backtester`: HTML/CSS/JS servidos tal cual), con una identidad
  visual propia y mas seria -- esto es una herramienta de asesor viendo
  alertas, no un cuestionario para un cliente principiante, asi que no
  comparte el estilo calido/dibujado a mano de PathFolio a proposito.

## Ejecutar en local

```bash
python -m pip install -r requirements.txt
python scripts/seed.py          # genera drift_monitor.db con datos de demo
python -m pytest tests/ -v      # 10 tests del motor puro
python -m uvicorn app.main:app --reload
# abrir http://127.0.0.1:8000
```

Con una clave real de Twelve Data en `.env` (ver `.env.example`), `seed.py`
descarga historico real en vez de generarlo.

## Estado

Desplegado y funcionando de punta a punta: base de datos real en Neon
(Postgres serverless, capa gratuita), backend en Render (capa gratuita) y CI
en GitHub Actions ejecutando `pytest` en cada push. Mismo nivel de "pieza de
portafolio en vivo" que sus hermanos `pathfolio` y `trading-backtester`, con
la salvedad de que el hosting gratuito de Render suspende el servicio tras
inactividad -- la primera visita tras un rato puede tardar en despertar.

### Por que Neon y no Supabase

Se evaluaron los dos. Supabase gratis pausa el proyecto tras una semana sin
actividad y no garantiza que se reanude solo -- mal encaje para una demo de
portafolio que alguien puede abrir una vez cada varias semanas. Neon esta
pensado justo para ese patron: la computa se suspende sola en inactividad y
se reanuda en el primer query siguiente, sin intervencion manual (ver
*Scale to Zero* en la skill `neon-postgres`). Ademas Supabase trae auth,
storage y funciones que este proyecto no usa para nada -- Neon da solo
Postgres, que es exactamente lo que hacia falta.

### Nota tecnica: pooled vs. direct, y el driver

Neon entrega dos cadenas de conexion para la misma base: una agrupada
(sufijo `-pooler`, por PgBouncer) para el trafico normal de la app, y una
directa para DDL. `app/db.py` usa la agrupada (`DATABASE_URL`) para las
consultas del panel y la directa (`DATABASE_URL_UNPOOLED`) solo para crear
o resetear el esquema -- una sentencia `CREATE TABLE` sobre una conexion en
modo transaccion de PgBouncer puede fallar o comportarse de forma rara.
SQLAlchemy usa `psycopg2` por defecto para URLs `postgresql://`; este
proyecto fuerza `psycopg` (v3) en su lugar porque tiene wheels binarios
para versiones de Python mas recientes.
