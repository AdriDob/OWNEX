# OWNEX — Importación, revisión y políticas de scope (Bloques 1–2)

## Qué hace

OWNEX puede recuperar, con credenciales de investigador y operaciones de lectura, programas y scopes desde:

- **HackerOne:** listado de programas, detalle, structured_scopes y scope_exclusions.
- **Bugcrowd:** programas, engagements y la última versión publicada de sus engagement briefs; el scope se toma del bloque scope.target_groups del brief publicado.
- **Intigriti:** API Researcher v1 beta habilitada. Usa un Personal Access Token de investigador con Bearer auth, obtiene programas accesibles, detalle, la versión actual de domains y las reglas de engagement. No reutiliza la Company API.

La importación **no** envía peticiones a los activos de los programas, no registra reglas en ScopeEnforcer, no activa Assets y no presenta reportes.

## Credenciales

Configurar en el archivo de entorno local protegido que utiliza OWNEX (no pegar tokens en conversaciones, logs, PRs ni archivos versionados):

    HACKERONE_API_USERNAME=
    HACKERONE_API_TOKEN=
    BUGCROWD_API_USERNAME=
    BUGCROWD_API_TOKEN=
    INTIGRITI_RESEARCHER_TOKEN=

HackerOne utiliza HTTP Basic con username y token de API. Bugcrowd utiliza el formato de autorización Token USERNAME:TOKEN.

Las credenciales anteriores HACKERONE_API_KEY y BUGCROWD_API_KEY no se aceptan como sustituto de estas credenciales de investigador para la importación de scope. Intigriti conserva INTIGRITI_API_KEY para integraciones legacy; el Researcher API requiere INTIGRITI_RESEARCHER_TOKEN separado.

## Ejecutar una sincronización

Se necesita una sesión válida de OWNEX. El endpoint es manual y está limitado a 25 programas por solicitud (por defecto, 10):

    POST /api/scope-import/hackerone/sync?limit=10
    POST /api/scope-import/bugcrowd/sync?limit=10
    POST /api/scope-import/intigriti/sync?limit=10

No existe un job de scheduler para estas rutas; la sincronización no se ejecuta en segundo plano. No se inició ninguna sincronización real como parte de este cambio porque no se proporcionaron credenciales de proveedor para ese fin.

Respuesta resumida:

- retrieved_programs: programas recuperados.
- imported / unchanged: snapshots nuevos o idénticos.
- incomplete: respuestas cuya integridad de scope no pudo demostrarse.
- assets_stored: filas de activos preservadas.
- authorization_enabled: siempre false en esta fase.

Los límites y el ritmo de llamadas se aplican dentro de los adaptadores. Los errores de proveedor se devuelven como error; no se convierten en una importación vacía exitosa. Las exclusiones de categorías/recompensas de HackerOne se guardan en `Program.provider_exclusions_text`, separado de `Program.exclusions_text`, para no sobrescribir exclusiones manuales ni confundirlas con activos fuera de alcance.

## Estados y significado

| Campo | Valores relevantes | Significado |
|---|---|---|
| Program.scope_state | imported_unverified, imported_incomplete, discovery_only, review_in_progress, reviewed_not_enforced | Estado del dato y de su revisión; ninguno activa escaneos por sí solo. |
| Program.scope_source | hackerone_authenticated_api, bugcrowd_authenticated_api, etc. | Procedencia del catálogo/snapshot. |
| ScopeDocument.source_type | authenticated_api | El documento provino de una API autenticada. |
| ScopeDocument.source_version | versión/contrato del adaptador | Versión del contrato usado para interpretar el payload. |
| ScopeDocument.is_complete | boolean | El adaptador pudo verificar que el documento de scope no estaba truncado ni tenía banderas críticas ausentes. |
| Asset.provider_in_scope | true / false / null | Bandera devuelta por el proveedor; no es permiso operativo de OWNEX. |
| Asset.eligible_for_bounty | true / false / null | Elegibilidad de recompensa reportada por el proveedor, separada del scope. |
| Asset.eligible_for_submission | true / false / null | Elegibilidad de envío reportada por el proveedor, separada del scope. |
| Asset.authorization_state | pending_review, import_incomplete, superseded_by_new_snapshot, legacy_unverified, discovery_only | Estado de procedencia del activo; las decisiones humanas viven en ScopeReviewDecision. |

En Intigriti, la colección versionada `domains` del programa se importa como la lista publicada de dominios en scope; la API Researcher v1 no expone un flag `is_in_scope` ni una lista estructurada de exclusiones de activos por dominio. Las reglas de engagement se conservan como política; por eso un programa sin versión de domains o sin reglas de engagement queda incompleto.

Todos los Assets creados por esta importación permanecen:

- is_in_scope = false
- is_active = false
- last_verified_at = null
- confidence = 0.0

Un snapshot nuevo invalida los Assets ligados al snapshot anterior (superseded_by_new_snapshot). Los Assets de catálogos públicos, sin procedencia autenticada, se guardan como discovery_only y tampoco se autorizan. Al sincronizar un scope autenticado, las filas legacy sin snapshot asociado se revocan como legacy_unverified, incluso si antes tenían flags de autorización.

## Persistencia e idempotencia

Cada snapshot conserva:

- Payload original del programa y del scope/engagement brief.
- Hash SHA-256 del contenido canonicalizado.
- Versión del contrato del proveedor y marca de tiempo del origen cuando está disponible.
- Assets normalizados y asociados al documento de origen.
- Diferencias frente al snapshot anterior (assets añadidos/eliminados y cambio en el hash del documento).

Un import idéntico no duplica el snapshot. Las respuestas incompletas también se conservan para revisión, pero nunca crean activos autorizables.

## Revisión humana y compilación de políticas (Bloque 2)

La revisión solo puede realizarla una cuenta OWNEX activa y con email verificado. La identidad se deriva del token de sesión firmado y se resuelve contra la tabla users. Las sesiones locales/anónimas y los identificadores de dispositivo no pueden aprobar scope.

El primer paso es obtener el snapshot más reciente y su hash:

    GET /api/scope-import/programs/{program_id}/snapshots/{scope_document_id}/review

La respuesta incluye cada Asset, las banderas originales del proveedor, las decisiones anteriores y las notas de completitud. Los snapshots incompletos pueden consultarse, pero no admiten decisiones ni finalización.

Para decidir un Asset se debe enviar el hash exacto mostrado por la respuesta, una decisión y una razón:

    POST /api/scope-import/programs/{program_id}/snapshots/{scope_document_id}/assets/{asset_id}/review

Ejemplo de cuerpo JSON para una inclusión:

    {
      "snapshot_hash": "<sha256-del-snapshot>",
      "decision": "include",
      "reason": "El proveedor lo marca dentro de scope y la URL corresponde al activo indicado."
    }

Para una exclusión se usa `decision: "exclude"` y se documenta el motivo. Cada decisión se añade al historial; nunca sobrescribe ni borra una decisión anterior. La última decisión del mismo reviewer/snapshot/asset prevalece para compilar. Una decisión `include` solo se admite cuando el proveedor marcó explícitamente `provider_in_scope=true` y el tipo de activo es compatible con el modelo actual.

Cuando **todos** los Assets del snapshot tengan decisión, se puede compilar una versión determinista:

    POST /api/scope-import/programs/{program_id}/snapshots/{scope_document_id}/finalize

    {
      "snapshot_hash": "<sha256-del-snapshot>"
    }

La política almacena las reglas incluidas y excluidas, el snapshot exacto, el usuario aprobador, la versión y un SHA-256 de su JSON canónico. El estado resultante es `approved_not_enforced`; el programa queda `reviewed_not_enforced`.

Para inspeccionar y volver a validar una versión:

    GET /api/scope-import/programs/{program_id}/policies/{policy_version_id}

Ese endpoint vuelve a comprobar que el hash del documento sigue siendo el actual y que el digest del JSON coincide. Devuelve las reglas tipadas, pero siempre informa:

- `enforcement_loaded = false`
- `authorization_enabled = false`

Si llega una nueva decisión humana, la política anterior se invalida hasta volver a finalizar. Si llega un nuevo snapshot del proveedor, las políticas antiguas quedan invalidadas, los Assets anteriores quedan `superseded_by_new_snapshot` y hace falta revisar de nuevo.

## Límites antes de reactivar motores

El bloque 2 persiste decisiones y compila una política auditable, y endurece el comparador de URL/domain/IP/CIDR; **no** constituye aún una capa de enforcement lista para activar tráfico. Siguen pendientes:

- Conectar un cargador persistente a cada cliente HTTP y comprobar la política antes de cada request.
- Volver a comprobar todos los redirects (incluidos redirects automáticos de clientes HTTP), sin confiar en un primer URL autorizado.
- Precedencia completa de exclusiones de path/puerto/subrecurso en las especificaciones de los tres proveedores.
- Revalidación/expiración de autorizaciones y pruebas de carrera entre cambio de snapshot y request.

No habilitar escaneos ni quitar la contención P0 por tener un snapshot `imported_unverified`, una decisión humana o una política `approved_not_enforced`.

## Bloque 3 — preautorización persistente (sin transporte)

La rama `feat/persistent-request-authorization-gate-20261231` introduce un primer andamio independiente de los motores HTTP:

- `ScopeRequestAudit` conserva la identidad solicitada, programa, snapshot, policy, URL exacta, método, decisión, razón, fingerprint y encadenamiento de redirecciones. Reserva campos para status, hash de respuesta y referencia de evidencia; no captura cuerpos ni credenciales.
- `evaluate_request_preflight()` vuelve a materializar la política persistida, verifica que programa/policy/snapshot sigan coincidiendo, exige snapshot autenticado completo y reciente (máximo predeterminado: 24 horas), y compara URL, host, puerto y ruta con la policy actual.
- Solo admite métodos no mutantes GET/HEAD/OPTIONS en esta fase. Cada destino de redirección debe evaluarse de nuevo y pertenecer al mismo programa y versión de política.
- Toda decisión, incluso una denegación, genera una fila de auditoría. El llamador conserva el control de la transacción SQLAlchemy y debe confirmar el commit para hacerla durable.
- Un resultado `preflight_allowed` **no autoriza tráfico**: `network_authorized` permanece siempre `false`. No hay integración con clientes HTTP ni reactivación de scanners.

El límite temporal, el ledger y la validación encadenada son el primer escalón. La protección TOCTOU entre la última comprobación y el envío real, la autorización method-aware por programa, la captura de respuesta real y la validación final de cada redirect en el transporte siguen pendientes y deben resolverse antes de conectar cualquier cliente HTTP.
