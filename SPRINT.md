# Sprint — Semana 2: Core API

> **Objetivo:** Modelos de appointments, máquina de estados, permissions RBAC, ViewSets core, services layer y signal de generación de slots.
> Timeline estimado: 5–8 PRs.

---

## Estado

| Paso | Descripción | Issue | PR | Estado |
|------|-------------|-------|----|--------|
| — | CI/CD workflows + Docker Compose + secrets | #11 | #12 | ✅ |
| 0 | Deuda técnica (3 fixes menores) | #13 | #27 | ✅ |
| 1 | Modelos de Appointments (TimeSlot, Appointment, MedicalNote) | #14 | #28 | ✅ |
| 2 | Permissions RBAC (8 clases) | #15 | #29 | ✅ |
| 3 | Tests de permissions (TDD: positivo + negativo por clase) | #16 | #29 | ✅ |
| 4 | Services layer + tests | #17 | #30 | ✅ |
| 5 | Signal post_save en Schedule + tests | #18 | #31 | ✅ |
| 6 | Management command `generate_slots` + tests | #19 | #32 | ✅ |
| 7 | ViewSets + Serializers | #20 | #33 | ✅ |
| 8 | Tests de integración | #21 | #34 | ✅ |
| 9 | Auditoría post-sprint: SOLID, DRY, coverage | #36 | #35 | ✅ |

---

## Checklist acumulativo — Semana 2

- [x] `python manage.py migrate` corre sin errores
- [x] Migraciones de appointments aplicadas
- [x] `pytest tests/ -v` pasa al 100% (169 tests, 99% cobertura)
- [x] Cobertura `apps/appointments/services.py` = 100%
- [x] Cobertura `apps/core/permissions.py` = 100%
- [x] Cobertura `apps/appointments/models.py` = 100%
- [x] Flujo completo: POST /api/token/ → POST /api/appointments/ → POST /api/appointments/{id}/confirm/
- [x] `python manage.py generate_slots` corre sin errores
- [x] Signal genera slots al crear un Schedule
- [x] GET /api/doctors/{id}/available-slots/ retorna slots disponibles
- [x] Ningún ViewSet accede al ORM directamente (todo via services o queryset)
- [x] Cobertura `apps/users/models.py` = 100%

---

## Deuda técnica registrada

- [x] Rate limiting en endpoints de auth → Issue #45 (Semana 3 — Paso 9)
- [x] CORS → Issue #45 (Semana 3 — Paso 9)
- [ ] Soft delete en Appointment para compliance médico — pospuesto a Semana 4

---

# Sprint — Semana 3: Polish + Producción

> **Objetivo:** Endpoints faltantes del PRD, filtros, Swagger, Admin personalizado, notificaciones email, rate limiting y deploy.
> Timeline estimado: 10 PRs.

---

## Estado

| Paso | Descripción | Issue | PR | Estado |
|------|-------------|-------|----|--------|
| 1 | UserViewSet (GET/PATCH /api/users/me/) + logout | #37 | #47 | ✅ |
| 2 | ScheduleViewSet — CRUD completo | #38 | #48 | ✅ |
| 3 | MedicalNoteViewSet — nested bajo appointments | #39 | #49 | ✅ |
| 4 | django-filter en Doctor, Appointment, Schedule | #40 | #50 | ✅ |
| 5 | drf-spectacular → Swagger en /api/docs/ | #41 | #51 | ✅ |
| 6 | Custom exception handler — formato estándar | #42 | #53 | ✅ |
| 7 | Admin personalizado (badge status + inlines) | #43 | #54 | ⏳ |
| 8 | Notificaciones email (3 tipos vía Resend) | #44 | — | ⬜ |
| 9 | Rate limiting en auth + CORS headers | #45 | — | ⬜ |
| 10 | Deploy Railway/Render + README completo | #46 | — | ⬜ |

---

## Checklist acumulativo — Semana 3

- [x] `GET /api/users/me/` retorna perfil del usuario autenticado
- [x] `POST /api/auth/token/blacklist/` invalida el refresh token
- [x] `GET/POST /api/schedules/` funcional con permisos correctos
- [x] `GET/POST /api/appointments/{id}/notes/` funcional (solo doctor dueño)
- [x] `?specialty=cardiology` filtra doctores correctamente
- [x] `?status=pending` filtra appointments correctamente
- [x] `PYTHONIOENCODING=utf-8 python manage.py spectacular --validate --fail-on-warn` sin errores
- [x] Swagger accesible en `/api/docs/` (local)
- [x] Errores de la API con formato `{detail, code, field_errors?}` consistente
- [x] AppointmentAdmin con badge de status en colores
- [x] DoctorAdmin con ScheduleInline
- [ ] Email en console al crear/confirmar/cancelar cita
- [ ] 6to request a `/api/auth/token/` en 1 minuto → 429
- [ ] `pytest --cov=apps` ≥ 85% total
- [ ] API desplegada en URL pública con Swagger accesible

---

## Notas técnicas registradas

- `AUTH_TOKEN_CLASSES` debe ser `"rest_framework_simplejwt.tokens.AccessToken"` (path completo) — PR #52
- `.env` no debe tener dos `DATABASE_URL` — la segunda pisa la primera y apunta a la DB de tests
- `PYTHONIOENCODING=utf-8` necesario en Windows para correr `spectacular` (carácter `→` en docstrings)
- `full_name` es `@property` en nuestro User, no `get_full_name()` (no hereda de `AbstractUser`)

---

# Sprint — Semana 4: Preparación fullstack

> **Objetivo:** Dejar la API lista para el frontend server-rendered (Django templates + HTMX, ver [ADR 0002](./docs/adr/0002-server-rendered-web-frontend.md)): Django LTS, registro público de pacientes y slots generados de forma continua.
> El sprint del frontend (`apps/web`) se planifica al cerrar este.

---

## Estado

| Paso | Descripción | Issue | PR | Estado |
|------|-------------|-------|----|--------|
| 20 | Django 5.2 LTS + DRF 3.18 + bumps de Dependabot (#121–#125) | #126 | #130 | ✅ |
| 21 | Registro público de pacientes (service + `POST /api/v1/users/register/`) | #127 | #131 | ✅ |
| 22 | `generate_slots` al arrancar el servicio en Render | #128 | #132 | ✅ |

---

## Checklist acumulativo — Semana 4

- [x] Django 5.2 LTS en producción, sin PRs de Dependabot pendientes
- [x] `POST /api/v1/users/register/` crea User + Patient y permite login inmediato en `/api/v1/token/`
- [x] Cada arranque o deploy en Render deja slots disponibles para los próximos 14 días (28 desde el Paso 26). Confirmado en los logs de Render tras el Paso 33: `Done. 432 new slots generated across 17 schedule(s).`
- [x] Gate de coverage ≥ 95% branch se mantiene (99.43%)

---

# Sprint — Semana 5: Frontend del paciente

> **Objetivo:** Un paciente puede registrarse, iniciar sesión, buscar doctores, reservar y cancelar citas desde la web (Django templates + HTMX), en español o inglés y con horarios en hora de Chile.
> Decisiones: [ADR 0002](./docs/adr/0002-server-rendered-web-frontend.md) (frontend, Tailwind sin Node, i18n es/en, sin Alpine) y [ADR 0003](./docs/adr/0003-clinic-time-zone.md) (`America/Santiago`).
> El panel del doctor queda para el sprint siguiente.

---

## Estado

| Paso | Descripción | Issue | PR | Estado |
|------|-------------|-------|----|--------|
| 23 | Horarios en hora de Chile (`TIME_ZONE`, generación de slots, data migration) | #133 | #143 | ✅ |
| 24 | Base web: `apps/web`, layout, Tailwind (`django-tailwind-cli`), HTMX, i18n es/en; Dockerfile Alpine | #134 | #148 | ✅ |
| 25 | Login, logout y registro web con sesión; RBAC web compartido con DRF | #135 | #149 | ✅ |
| 26 | Catálogo de doctores y slots disponibles (HTMX) | #136 | #150 | ✅ |
| 30 | **Bug**: re-reservar un slot liberado por cancelación (`OneToOne` → FK + unique parcial) y rechazar slots que ya empezaron. Va antes del 27 | #142 | #152 | ✅ |
| 31 | Render como Blueprint: `render.yaml` adopta el servicio `MedBook` (auto-sync). Va antes de mergear el 23 | #144 | #146 | ✅ |
| 32 | Producción en Docker Alpine (servicio nuevo `medbook-demo` vía Blueprint, en dos PRs: el servicio y después el retiro del nativo). Va después del 24 | #145 | #165, #166 | ✅ |
| 33 | Datos demo: comando `seed_demo` idempotente (doctores y horarios), activado en Render con `MEDBOOK_DEMO_DATA`. Va antes del 29 | #147 | #155 | ✅ |
| 27 | Reservar cita (services de booking, manejo de conflictos) | #137 | #153 | ✅ |
| 28 | Mis citas y cancelación; selector de visibilidad compartido con la API | #138 | #154 | ✅ |
| 29 | Páginas de error, accesibilidad, docs y verificación en Render | #139 | #156 | ✅ |
| 34 | **Bug**: email sin distinguir mayúsculas en el login (API y web) y unicidad case-insensitive en la DB. Independiente | #151 | #160 | ✅ |
| 35 | **Bug**: el paciente no puede cancelar una cita que ya empezó (API y web). Independiente | #157 | #161 | ✅ |
| 36 | Trato Dr./Dra. según el médico (campo traducible; las tres doctoras demo). Va antes del 37 | #158 | #162 | ✅ |
| 37 | **Bug**: correos en español y con la hora de Chile (hoy en inglés y en UTC). Va después del 36 | #159 | #163 | ✅ |
| 38 | Envío real de correos con Resend (dominio propio, `RESEND_API_KEY` y un `on_commit` que no convierta en 500 una reserva guardada). Para más adelante | #164 | — | ⬜ |
| 39 | Limpieza corta: `/health/` sin redirección a HTTPS, trato del médico en el log de `generate_slots`, el `web` de compose como la imagen de producción y sin `version` en los compose | #167 | #168 | ✅ |

---

## Checklist acumulativo — Semana 5

- [x] Un horario de 09:00–17:00 se ve como 09:00–17:00 en Chile, en verano y en invierno
- [x] Flujo completo en la web: registro → login → doctores → reserva → mis citas → cancelación (verificado en local con Chrome en el Paso 29, con teclado y a 375 px, y en Render el 2026-10-26)
- [x] UI en español por defecto y en inglés con el selector; la API sigue respondiendo en inglés
- [x] Ninguna view web accede al ORM: todo pasa por services o selectors (revisado en el Paso 29: cada `get_queryset` de `apps/web/views.py` llama a un service)
- [x] Build de Tailwind en Render, Docker y CI; `.mo` al día (chequeo en CI)
- [x] Gate de coverage ≥ 95% branch se mantiene (99.6%)
- [x] Páginas 403, 404 y 500 con el layout; navegación con teclado, foco en los modales y en los swaps, región viva para los lectores de pantalla y contraste AA en los botones (Paso 29)
- [x] Producción en la imagen Docker (`medbook-demo`) verificada y el servicio nativo retirado (Paso 32)

---

## Notas técnicas registradas — Semana 5

- Windows no trae gettext: `winget install mlocati.GetText` (o correr `makemessages` dentro de Docker). Render no lo necesita porque los `.mo` se versionan.
- `django-tailwind-cli` descarga el binario de Tailwind en el primer `tailwind build`; en Render ocurre durante el `buildCommand`. No detecta musl: el Dockerfile Alpine (Paso 24) baja `tailwindcss-linux-<arch>-musl`, lo verifica con el sha256 del release y lo usa vía `TAILWIND_CLI_PATH`. Ese binario (Bun) necesita `libstdc++`, que solo se instala en la etapa builder.
- `makemessages` en Windows escribe rutas `.\apps\...` en los comentarios de ubicación, y en Linux saldrían con `/`: por eso se usa `--no-location` y CI compara el resultado ignorando solo `POT-Creation-Date`. El `.mo` compilado con gettext 1.0 (Windows) y 0.21 (Ubuntu 24.04) es idéntico byte a byte (verificado).
- `production.py` redefinía `MIDDLEWARE` completo: `LocaleMiddleware` y `HtmxMiddleware` no habrían llegado a producción. Ahora inserta WhiteNoise en la lista de `base.py` (test en `tests/unit/test_production_settings.py`).
- El stack de `docker compose up` corre gunicorn con settings locales y sin WhiteNoise, así que no sirve estáticos (ni el CSS de la web ni el del admin). Se pensó resolverlo en el Paso 32, pero ese paso no cambia el servicio `web` de compose (ver Pendientes por decidir).
- El servicio de Render se creó a mano (sin Blueprint), así que `render.yaml` se ignoraba. El Paso 31 lo convierte en Blueprint (adopción por nombre: misma URL y mismos secretos) y desde ahí manda el archivo.
- Django no desactiva el idioma que activó un request, así que se filtraba entre tests del mismo hilo. `tests/conftest.py` lo resetea antes y después de cada test (Paso 25).
- El login web y el de la API comparten presupuesto por IP: `ThrottleMixin` usa las mismas clases DRF (`LoginRateThrottle`, `RegisterRateThrottle`), con el mismo scope y la misma cache key (Paso 25).
- GitGuardian marcó passwords escritos en los tests del PR #149 (3 valores, 7 ocurrencias). Se reescribió la rama para sacarlos y se limpió el repo entero: los tests generan passwords con `tests.factories.random_password()`, CI y el Dockerfile generan su `SECRET_KEY`, y compose y `local.py` leen todo desde `.env` sin defaults. Regla en `CLAUDE.md`: nunca escribir un password ni un secreto, ni siquiera uno falso.
- Las especialidades sembradas por `0003_data_specialties` están en inglés en la DB. La web muestra `Specialty.display_name` (`gettext` del nombre; los msgids se marcan con `gettext_noop` en `apps/doctors/models.py`) y la API mantiene el nombre guardado. Una especialidad creada en el admin se ve tal cual hasta que se agregue su traducción (Paso 26).
- El `TransactionTestCase` de la concurrencia de reservas vacía las tablas, así que con `--reuse-db` los datos de las data migrations (las especialidades) pueden no estar. Los tests crean lo que usan (Paso 26).
- El endpoint `available-slots` de la API filtraba por fecha y devolvía también los slots de hoy que ya empezaron. La web (`get_available_slots_week`) filtra por `start_datetime > now` desde el Paso 26; la API y la validación de reservas, desde el Paso 30.
- La web deja navegar 4 semanas de slots (`BOOKING_WEEKS_AHEAD`), así que el arranque en Render pasa de `generate_slots --days=14` a `--days=28`. `tests/unit/test_render_blueprint.py` falla si `render.yaml` vuelve a quedar por debajo (Paso 26).
- Re-reservar un slot cancelado no daba 500 en la API, como decía el #142, sino 400 ("appointment with this slot already exists"): DRF agrega solo un `UniqueValidator` para un `OneToOneField`. Llamando al service, como lo hará la web, sí era un `IntegrityError` (500). Con el `ForeignKey` y el índice único parcial ya no hay validador automático: el service da 400 y un conflicto da 409 (Paso 30, ADR 0004).
- Los tests de la data migration 0002 la llamaban con los modelos actuales, y se rompieron cuando `TimeSlot.appointment` pasó a `appointments`. Ahora usan el estado histórico de la migración, igual que `migrate` (Paso 30).
- Desde el 2026-10-24, Smart App Control de Windows bloquea el `python.exe` sin firma que uv escribe dentro de un venv (os error 4551). El `.venv` se recrea con `python -m venv` y pip, que es lo que pide este repo de todos modos (Paso 30).
- La confirmación de la reserva es un `<dialog>` nativo: el slot lo carga con HTMX y `web/js/booking-dialog.js` (un listener de 6 líneas) llama a `showModal()` en `htmx:afterSwap`. Cerrar no necesita JS: Esc y los `<form method="dialog">`. El preflight de Tailwind le quita el `margin: auto` al `<dialog>`, por eso lleva `m-auto`. "Cancelar" usa `form="booking-dialog-cancel"` porque un `<form method="dialog">` dentro del formulario de la reserva sería un form anidado. Sin JS, el mismo link abre la página completa de confirmación (Paso 27).
- Los errores de `validate_appointment_booking` eran strings en inglés. Ahora son `gettext_lazy`: la web los muestra en español y la API sigue en inglés gracias a `EnglishApiMiddleware` (test en `test_api_language.py`). Un error en el modal lo vuelve a renderizar con el mensaje y refresca la semana de atrás con `hx-swap-oob`; una reserva exitosa responde `HX-Redirect` a la semana del slot (Paso 27).
- `ScheduleFactory` (lunes) dispara la señal que genera 7 días de slots. Si el test corre un domingo, "mañana 10:00" ya existe y un `TimeSlotFactory` a esa hora choca con `unique_slot_per_schedule_start`. `test_web_booking.py` usa `bare_schedule()`, que borra los slots de la señal (Paso 27).
- "Mis citas" separa por fecha: Próximas son las que no han empezado, en cualquier estado, y Pasadas las que ya empezaron. Una cita cancelada sigue en Próximas con su badge, también si la canceló el médico. Reservar ahora lleva a "Mis citas"; en el Paso 27 volvía al médico porque la página no existía (Paso 28).
- El filtrado por rol del `AppointmentViewSet` pasó a `appointments_visible_to(user)`, que comparten la API y la web. Con los tres roles la API responde igual (sus tests no cambiaron); un usuario anónimo o con un rol desconocido ya no ve todas las citas, no ve ninguna (Paso 28).
- Al cancelar con HTMX, la respuesta reemplaza el bloque de estado (`#appointment-<pk>-status`: badge y botón), que está en la fila de la lista y en el detalle, vía `HX-Retarget`. El mensaje entra fuera de banda a `#messages`, que ahora siempre está en la página (región `role="status"`). `booking-dialog.js` pasó a ser `dialog.js`: abre el `<dialog>` cuando HTMX le pone contenido y lo cierra cuando un form de adentro actualiza algo de afuera. `htmx:afterSwap` se dispara sobre el target, no sobre el form, así que el script usa `event.detail.requestConfig.elt` (Paso 28).
- Las etiquetas de `Appointment.Status` son `gettext_lazy`, sin migración (`makemigrations --check` limpio). `/api/schema/` sigue en inglés gracias a `EnglishApiMiddleware`; `manage.py spectacular` desde la consola no tiene request y describe los estados en español (`LANGUAGE_CODE`) (Paso 28).
- `seed_demo` crea los 6 doctores de `apps/doctors/demo.py` solo con `MEDBOOK_DEMO_DATA=true`, que `render.yaml` define para producción. Un doctor demo cuenta como existente si su email (sin importar mayúsculas) o su licencia ya están usados, y las filas existentes nunca se modifican. Así un doctor parecido creado en el admin no lo hace fallar, y en la DB de dev (los 6 del Paso 27 ya tienen `DEMO-001`…`DEMO-006`) no crea nada. `create_user()` sin contraseña guarda una inutilizable, sin escribir ninguna credencial. El horario sabatino de Felipe Araya en dev pasó en la demo a martes y jueves de 15:00 a 18:00, para quedar de lunes a viernes como pedía el #147 (Paso 33).
- `test_render_blueprint.py` ahora lee `render.yaml` con PyYAML en vez de buscar con regex en el texto, y verifica que `seed_demo` corra antes de `generate_slots` y en su subshell. PyYAML venía solo como dependencia de drf-spectacular; ahora está declarado en `requirements/local.txt` (Paso 33).
- Un merge que cambia `render.yaml` dispara dos deploys en Render: primero el auto-deploy con la configuración anterior y después el del Blueprint con la nueva. Para confirmar un cambio de `startCommand`, hay que mirar el log del segundo (Paso 33).
- La página 500 se renderiza sin contexto: no hay request, ni `user`, ni la variable `LANGUAGE_CODE` del context processor. `base.html` lee el idioma con `{% get_current_language %}` y `500.html` vacía el bloque `nav`. Con `DEBUG = True`, que es lo que usan `local.py` y `test.py`, Django muestra sus páginas de debug, así que `test_web_errors.py` pone `DEBUG = False` y sus tests de la 500 corren sin acceso a la DB (Paso 29).
- `{% translate %}` no escapa el texto del template: el apóstrofo de "don't" sale tal cual, no como `&#x27;`. Un test que esperaba el escape falló en el GREEN y se corrigió el test (Paso 29).
- `#messages` y `#live-status` se actualizan fuera de banda con `hx-swap-oob="innerHTML"`. Con `"true"` HTMX reemplazaba el nodo de la región viva, y muchos lectores de pantalla no anuncian una región recién insertada (Paso 29).
- Los links de semana, pestañas y paginación están dentro del contenido que reemplazan. En Chrome, el foco caía a `<body>` al usarlos con teclado (el siguiente Tab seguía desde el bloque nuevo, pero el lector de pantalla no tenía dónde quedarse). htmx 2 devuelve el foco al elemento con el mismo `id` en el contenido nuevo, así que esos links ahora tienen un `id` fijo (`week-next`, `tab-past`, `doctors-next`…). Si el link desaparece (la última semana o la última página), el foco vuelve a caer al body. Se detectó al revisar la web en Chrome (Paso 29).
- Las capturas de `docs/screenshots/` salen de la DB de dev con una paciente de prueba ficticia: 1088×735 en escritorio y 375×812 en móvil. La ventana de Chrome estaba maximizada y no se podía achicar, así que las de escritorio son un recorte del área del contenido y la de móvil, un iframe de 375 px del mismo origen. Ese iframe necesitó `X_FRAME_OPTIONS = "SAMEORIGIN"` en un settings temporal que no se versiona (Paso 29).
- El login ignora las mayúsculas del email desde el Paso 34. Las tres vías (web, admin y `/api/v1/token/`) pasan por `ModelBackend`, que llama a `UserManager.get_by_natural_key`; con `email__iexact` ahí se arreglan las tres. En Postgres `iexact` usa `UPPER()`, así que no aprovecha el índice de `Lower("email")`; a esta escala no importa, porque la restricción está por integridad. Antes de la migración no había duplicados posibles en producción: el registro y `seed_demo` revisan `email__iexact` desde que existen, y el admin no se había usado (Paso 34).
- `DUPLICATE_EMAIL_MESSAGE` pasó de `users/services.py` a `users/models.py`, porque la restricción lo usa como `violation_error_message`. Sin eso, el admin mostraría el mensaje genérico de Django, "Constraint “unique_user_email_ci” is violated.". `services` lo reexporta (Paso 34).
- `test_auth_api.py` no limpiaba la caché del throttle de login (5/minuto por IP). Con los tests nuevos superaba el límite y `test_token_refresh` recibía 429. Ahora tiene el mismo fixture `clear_throttle_cache` que `test_web_auth.py` (Paso 34).
- `test_returns_available_slots_for_doctor` fallaba los lunes después de las 16:30. `ScheduleFactory` es de lunes y la señal genera 7 días desde hoy, así que un lunes en la tarde todos sus slots ya habían empezado y la API los omite (Paso 30). `test_reserved_slots_are_excluded` tenía el mismo problema, pero lo ocultaba con un `if slot:`. Los dos usan ahora un horario del día de mañana (Paso 34).
- `can_be_cancelled()` ahora lee `self.slot`. La API y la web ya traen el slot en la misma consulta (`appointments_visible_to` hace `select_related("slot__schedule")`), así que el `can_cancel` de la lista no agrega consultas (Paso 35).
- El `InvalidTransition` de una cita que ya empezó dice "Cannot cancel an appointment that has already started.", en inglés como los demás mensajes del modelo. El issue pedía `gettext_lazy`, pero la API siempre responde en inglés y la web muestra su propio `CANNOT_CANCEL_MESSAGE` traducido, así que una traducción del modelo no la vería nadie (Paso 35).
- Las etiquetas de `Doctor.Title` usan el mismo msgid "Dr." con dos contextos de `pgettext_lazy` ("doctor title" y "female doctor title"): en español salen "Dr." y "Dra.", y en inglés las dos dicen "Dr.". Por eso el admin en inglés muestra "Dr." dos veces en el selector; el `help_text` del campo lo explica (Paso 36).
- La data migration `0006_demo_doctors_title` busca a las doctoras por licencia (`DEMO-001`, `DEMO-003`, `DEMO-005`) y no importa `demo.py`, porque una migración no debe depender de código que puede cambiar. `test_matches_the_demo_data` compara esas licencias con las de `demo.py` (Paso 36).
- Los correos salen en `transaction.on_commit`, dentro del request que los dispara. Una cita reservada o confirmada por la API tenía el idioma activo en inglés (`EnglishApiMiddleware`), así que el idioma del correo dependía de por dónde llegó la acción. Por eso `_send_to_patient` arma todo dentro de `translation.override(settings.LANGUAGE_CODE)`, y los asuntos son `gettext_lazy` para que se traduzcan ahí y no al importar el módulo (Paso 37).
- En los tests unitarios de correos, el slot se relee desde la DB antes de enviar. Recién creado, `start_datetime` conserva la zona de Chile con que se construyó, y un `strftime` sin convertir mostraría las 10:00 igual; leído de la DB vuelve en UTC, como en producción (Paso 37).
- `moment_of` (día, fecha y hora de un slot en hora de Chile) pasó de `apps/web/views.py` a `apps/core/utils.py`, porque `notifications` no debe importar desde `web`. Los mensajes de la web no cambiaron (Paso 37).
- El texto de los correos pone al médico en su propia línea ("Profesional: Dra. Carla Soto"). Dentro de la frase habría que elegir artículo según el trato ("con la Dra.", "con el Dr."). La fecha va sin año, igual que en la web, porque las reservas son a cuatro semanas como máximo (Paso 37).
- Render no cambia el runtime de un servicio existente, así que la imagen corre en un servicio nuevo, `medbook-demo`, que el Blueprint crea al mergear. Las variables `sync: false` solo se piden al crear un Blueprint, no al agregarle un servicio: los secretos de `medbook-demo` se ingresan a mano y su primer deploy falla hasta que estén (Paso 32).
- El arranque de la imagen vive en `scripts/start-production.sh`, su CMD, y no en un `dockerCommand`. La documentación de Render no dice cómo trata las comillas de un `/bin/sh -c "…"`, y con el script la imagen arranca igual en cualquier plataforma. Con `exec`, gunicorn queda como PID 1 y recibe la señal de parada (Paso 32).
- `.gitattributes` fija LF en los `*.sh`. Con `core.autocrlf` en Windows el script saldría con CRLF, y el `sh` de Alpine falla en `set -e` ("illegal option -"). `test_has_unix_line_endings` lo revisa (Paso 32).
- Mientras convivieron los dos servicios, `test_render_blueprint.py` corrió los chequeos del arranque sobre ambos: el `startCommand` del nativo y el script del Docker, leído sin comentarios. Con comentarios, `index("ensure_superuser")` encontraba la palabra en la cabecera del script. Con el nativo retirado, los chequeos leen solo el script y un test exige que `medbook-demo` sea el único servicio web (Paso 32).
- Prueba local de la imagen contra la DB de dev, con `docker compose run`, settings de producción y `PORT=10000`: `migrate` sin cambios, `seed_demo` sin doctores nuevos, `generate_slots` con 28 slots, gunicorn en el 10000 como `appuser`, `/health/` 200, el CSS de Tailwind servido por WhiteNoise, y sin `X-Forwarded-Proto: https` un 301 a HTTPS. Desde Git Bash el comando necesita `MSYS_NO_PATHCONV=1`, o `/bin/sh` llega a Docker como `C:/Program Files/Git/usr/bin/sh` (Paso 32).
- Primer deploy en Render de `medbook-demo` con los secretos copiados desde `MedBook` (2026-10-27): `migrate` sin cambios, "Superuser already exists" (la misma DB de producción), 0 doctores demo nuevos, 0 slots nuevos en 17 horarios, gunicorn en el 10000 y ningún WARNING. Por HTTPS, `/health/` 200, la web en español, el CSS servido y los mismos headers de seguridad que el servicio nativo (Paso 32).
- En el log de un deploy Docker, la vista sin filtro no mostró las primeras líneas del arranque (`migrate`, `ensure_superuser`, `seed_demo`); buscándolas sí aparecen. Render también avisa "No open ports detected" mientras corre el arranque, porque gunicorn abre el puerto al final, y sigue esperando hasta encontrarlo (Paso 32).
- Los health checks de Render mandan como `Host` el subdominio `onrender.com` del servicio, o un dominio propio verificado si lo hay, y aceptan cualquier 2xx o 3xx. Por eso `ALLOWED_HOSTS` puede ser solo `medbook-demo.onrender.com` (Paso 32).
- `SECURE_REDIRECT_EXEMPT` se compara con la ruta sin la `/` inicial, así que `/health/` queda exento con `^health/$`. Todo lo demás sigue respondiendo 301 por HTTP (Paso 39).
- Un servicio con `profiles` no arranca con `docker compose up`, pero sí cuando se lo nombra: `docker compose up web` activa su perfil y levanta también `db`, del que depende. `docker compose config --services` lista solo `db` sin perfil, y `db` y `web` con `--profile image`. Sin `version`, Compose dejó de avisar que está obsoleto (Paso 39).
- Prueba local de la imagen con `docker compose up --build web` contra la DB de dev: `migrate` sin cambios, `ensure_superuser` se salta (el servicio no recibe credenciales), 0 doctores demo nuevos, 0 slots nuevos en 16 horarios con el trato en el log ("Dra. Camila Herrera", "Dr. Matías Fuentes") y gunicorn en el 10000. Por HTTP, `/health/` 200 y `/` y `/api/docs/` 301 a HTTPS; con `X-Forwarded-Proto: https`, `/` 200 y el CSS de Tailwind 200 (Paso 39).

### Pendientes por decidir

- **Idioma de la API**: decidido, se mantiene en inglés (`EnglishApiMiddleware`, ADR 0002). La API la consumen desarrolladores y clientes, y todo su contrato (rutas, campos, estados, `code`, Swagger) está en inglés. Los mensajes que ve el paciente salen de la web, que los traduce (por ejemplo, el login web dice "Correo o contraseña incorrectos." y `/api/v1/token/` responde el mensaje en inglés de SimpleJWT). Si aparece un cliente en español, se evalúa respetar `Accept-Language` con inglés por defecto.
- **Email sensible a mayúsculas en el login**: `normalize_email` solo baja a minúsculas el dominio y el login busca el email exacto, así que quien se registró como `Ana@example.com` no entra con `ana@example.com` (ni en la API ni en la web). La unicidad sí es case-insensitive. Viene de antes del sprint. Decidido: no distinguir mayúsculas, se corrige en el Paso 34 (#151). **Resuelto en el Paso 34**: `get_by_natural_key` busca con `email__iexact` y la restricción `unique_user_email_ci` (sobre `Lower("email")`) impide dos cuentas con el mismo email.
- **Correo de confirmación en inglés y en UTC** (detectado en el Paso 27): `send_appointment_created` arma el texto en inglés y formatea la hora con `strftime("%Y-%m-%d %H:%M UTC")`, así que una hora de las 10:00 en Chile dice "13:00 UTC". Pasa lo mismo con los correos de confirmación y cancelación. Viene de antes de la web. Propuesta: correos en el idioma de la web (español por defecto) y con la hora de Chile. Va en el Paso 37 (#159). Decidido: siempre en el idioma de la clínica (`LANGUAGE_CODE`), sin un campo de idioma en `User`. **Resuelto en el Paso 37**: los correos se arman con `translation.override(LANGUAGE_CODE)` desde templates `.txt`, con la hora de Chile ("lunes 19 de julio, 10:00 (hora de Chile)") y el trato del médico, igual si la acción vino de la web o de la API.
- **Correos sin envío real en producción** (detectado en el Paso 37): `render.yaml` usa `django.core.mail.backends.console.EmailBackend`, así que los correos solo quedan en los logs de Render. django-anymail ya está configurado para Resend, pero activarlo necesita un dominio propio verificado (el remitente `noreply@medbook.com` no es nuestro), `RESEND_API_KEY` en el dashboard y que un error de Resend en `on_commit` no convierta en 500 una reserva ya guardada (hoy `fail_silently=False`). Además, la demo es pública: con envío real, cualquiera podría registrar un correo ajeno y hacerle llegar correos. Decidido: para más adelante, no es prioritario. Va en el Paso 38 (#164).
- **Sesión expirada con el modal de reserva abierto** (detectado en el Paso 27): HTMX sigue el redirect al login y metería la página de login dentro del modal. Propuesta: que `RoleRequiredMixin` responda `HX-Redirect` al login cuando el request es HTMX. **Resuelto en el Paso 29**: un request HTMX anónimo recibe `HX-Redirect` a `/login/?next=<página donde estaba>`. La página sale de `HX-Current-URL`, y se ignora si es de otro origen.
- **Paciente sin perfil** (detectado en el Paso 27): un usuario con rol paciente creado desde el admin sin su `Patient` da 500 al reservar, en la web y en la API (`request.user.patient_profile`). El registro público siempre crea el perfil. Propuesta: crearlo también desde el admin, o responder un error claro. **Resuelto en el Paso 29**: `UserAdmin.save_model` llama a `ensure_patient_profile`, que crea el `Patient` cuando el usuario se agrega como paciente o pasa a ese rol.
- **"Dr." para todas las médicas** (detectado en el Paso 27): `Doctor.__str__` antepone "Dr." siempre, así que la web muestra "Dr. Carla Soto"; los correos hacen lo mismo. El modelo no guarda cómo tratar a cada médico. Propuesta: un campo de tratamiento (Dr./Dra.) traducible, o mostrar solo el nombre. Va en el Paso 36 (#158). Decidido: el campo `Doctor.title` (`dr`/`dra`, default `dr`), con una data migration para las doctoras demo que ya existían y sin exponerlo en la API. **Resuelto en el Paso 36**: la web en español muestra "Dra. Carla Soto" y en inglés "Dr. Carla Soto". Los correos siguen con "Dr." fijo hasta el Paso 37.
- **Cancelar una cita que ya pasó** (detectado en el Paso 28): `cancel_appointment` solo revisa el estado, así que la API (y la URL de cancelar de la web) dejan cancelar una cita `pending` o `confirmed` que ya ocurrió, y liberan un slot del pasado. La web oculta el botón en las citas que ya empezaron. Propuesta: que el paciente solo pueda cancelar antes de la hora, y el médico siempre. Va en el Paso 35 (#157). Decidido: nadie cancela una cita que ya empezó, ni el paciente ni el médico, que la cierra como completada o inasistencia. **Resuelto en el Paso 35**: `can_be_cancelled()` exige que el slot no haya empezado, así que la API responde 400 y la URL de la web muestra el mensaje, en el modal y sin JS.
- **Foco después de cancelar** (detectado en el Paso 28): al cerrarse el modal, el link que lo abrió ya no existe y el foco queda en `<body>`. El mensaje se anuncia (región `role="status"`), pero conviene mover el foco al estado de la cita. **Resuelto en el Paso 29**: el bloque de estado tiene `tabindex="-1"` y `dialog.js` le pasa el foco al cerrar el modal.
- **"Dr." fijo en el log de `generate_slots`** (detectado en el Paso 32): la línea de cada horario escribe `(Dr. <email>)`, así que en los logs de Render una doctora aparece como "Dr. camila.herrera@…". El Paso 36 no lo tocó porque no usa `str(doctor)`. Solo afecta los logs. Propuesta: escribir `str(schedule.doctor)` ("Dra. Camila Herrera"). **Resuelto en el Paso 39**: cada línea dice `Schedule <id> (Dra. Camila Herrera): N new slots`, sin el email.
- **`docker compose up` sin estáticos** (detectado en el Paso 24): el servicio `web` de compose corre gunicorn con settings locales, que no traen WhiteNoise, así que la web sale sin CSS. El Paso 32 no lo cambia: la imagen sí sirve estáticos con settings de producción, pero esos exigen HTTPS. En dev se usa `runserver`, que sí los sirve. Propuesta: decidir si el servicio `web` sigue en compose. Decidido: se queda, pero como la imagen de producción. **Resuelto en el Paso 39**: `docker compose up` levanta solo Postgres, y `web`, detrás del perfil `image`, arranca con el CMD de la imagen, settings de producción, `PORT=10000` publicado en el 8001 y los valores no secretos de `render.yaml`. `test_compose.py` los mantiene alineados. En dev se sigue usando `runserver`.
- **El health check podría no tocar la DB** (detectado en el Paso 32, sin verificar): Render da por sano cualquier 3xx. Si su health check llega por HTTP sin `X-Forwarded-Proto: https`, `SECURE_SSL_REDIRECT` responde 301 y el check pasa sin que `/health/` consulte la base. No se pudo comprobar porque gunicorn no escribe un log de accesos. Propuesta: verificarlo (por ejemplo, con un log temporal de los requests a `/health/`) y, si pasa, eximir `/health/` de la redirección con `SECURE_REDIRECT_EXEMPT`. **Resuelto en el Paso 39**: se eximió sin verificar antes, porque la exención sirve en los dos casos. `/health/` responde 200 o 503 según la DB, llegue el check por HTTP o por HTTPS.

---

# Sprint — Semana 6: Panel del doctor

> **Objetivo:** Un doctor ve su agenda (hoy, próximas y pasadas), confirma, cancela, completa o marca la inasistencia de sus citas, escribe notas médicas y maneja sus horarios semanales desde la web. En la demo pública, cualquiera puede entrar como uno de los doctores demo.
> Decisiones: [ADR 0005](./docs/adr/0005-doctor-panel-and-demo-access.md) (alcance del panel, horarios que solo se crean o desactivan, completar solo citas ya empezadas, admins al admin de Django y acceso demo como doctor).
> Los bugs de horarios van primero, como el Paso 30 en la Semana 5.

---

## Estado

| Paso | Descripción | Issue | PR | Estado |
|------|-------------|-------|----|--------|
| 40 | Plan de la Semana 6 y ADR 0005 | #169 | #178 | ✅ |
| 49 | **Bug**: las citas nunca se borran (el DELETE en duro dejaba el slot reservado por nadie y borraba las notas médicas); un admin las cancela. Va antes del 41 | #184 | #186 | ✅ |
| 50 | **Bug**: la API respeta a los médicos desactivados (los listaba y reservaba sus slots; la web no), y la guía E2E al día con la API. Va antes del 41 | #185 | #187 | ✅ |
| 41 | **Bug**: un horario desactivado deja sus slots futuros reservables (bloquearlos al desactivar, no liberarlos al cancelar y no duplicar momentos al generar) | #170 | #188 | ✅ |
| 42 | **Bug**: horarios superpuestos; la API deja de editar horarios (PATCH → 405) y la señal genera 28 días | #171 | #189 | ✅ |
| 43 | Entrar como doctor demo desde el login (solo con `MEDBOOK_DEMO_DATA`) y aviso de demo pública | #172 | #190 | ✅ |
| 44 | Agenda del doctor en `/panel/` (hoy, próximas, pasadas); admins al admin de Django | #173 | #191 | 🔄 |
| 45 | Ficha de la cita y acciones del doctor; completar e inasistencia solo con la cita ya empezada | #174 | — | ⬜ |
| 46 | Notas médicas en la ficha (services compartidos con la API) | #175 | — | ⬜ |
| 47 | Horarios del doctor: ver, agregar y desactivar | #176 | — | ⬜ |
| 48 | Cierre: accesibilidad, docs y verificación en Render | #177 | — | ⬜ |

---

## Checklist acumulativo — Semana 6

- [ ] Desactivar un horario bloquea sus slots libres y mantiene las citas reservadas, en la API y en la web
- [ ] No se aceptan horarios superpuestos y un horario nuevo no abre un segundo slot donde el doctor ya tiene uno
- [ ] Flujo completo en la web: registro como paciente → reserva con un doctor demo → entrar como ese doctor → confirmar → nota médica → desactivar un horario (local con Chrome, con teclado y a 375 px, y en Render)
- [ ] El acceso demo solo existe con `MEDBOOK_DEMO_DATA=true` y solo para los doctores demo; ningún password creado ni publicado
- [ ] El panel muestra el nombre del paciente y nunca su email
- [ ] Ninguna view web accede al ORM: todo pasa por services
- [ ] Gate de coverage ≥ 95% branch se mantiene

---

## Notas técnicas registradas — Semana 6

- Al planificar (Paso 40) aparecieron tres huecos en los horarios que ya tiene la API: un `DELETE` desactiva el horario pero deja sus slots `available`, un `PATCH` de horas no toca los slots y solo la constraint (`doctor`, `day_of_week`, `start_time`) impide superposiciones. Se corrigen en los Pasos 41 y 42 (ADR 0005).
- `TimeSlot.Status.BLOCKED` ya existía, pero ningún código lo asignaba: solo los tests revisan que un slot bloqueado no se liste ni se reserve. Desde el Paso 41 marca los slots libres de un horario desactivado.
- Una revisión del proyecto (2026-12-07) confirmó con pruebas de sondeo, además de los bugs ya planificados (41, 42 y 45), siete problemas nuevos. Dos son pasos propios: el DELETE de citas (Paso 49) y los médicos desactivados en la API (Paso 50). Los demás se sumaron a sus pasos: el horario creado inactivo que abre slots (#170), la duración de consulta 0, que deja `generate_slots` en un bucle infinito (#171), las transiciones sin bloqueo de fila, el PATCH del motivo por el doctor y la acción masiva de inasistencia del admin (#174), y las notas en citas canceladas (#175).
- El DELETE de citas no pasaba por la máquina de estados: el slot quedaba `reserved` sin cita y las notas se borraban en cascada. Decidido: las citas nunca se borran. La API saca `delete` de `http_method_names` (como ya hacía con PUT, así que tampoco sale en el esquema), el admin de Django no las borra y `MedicalNote.appointment` pasa a `PROTECT`. Un admin corrige una cita cancelándola: `cancel` acepta `IsAdminRole`. El test que exigía 403 a un admin que cancela pasó a exigir que pueda (Paso 49).
- La API usa ahora los mismos selectores que la web: `DoctorViewSet` toma sus doctores de `list_doctors()` y el campo `slot` de la reserva, de `list_time_slots()`. Un doctor desactivado da 404 en su detalle y en `available-slots`, y reservar uno de sus slots da 400, como un id que no existe. El `ordering` por defecto del `DoctorViewSet` salió para que mande el orden del service (apellido, nombre y pk): antes dos doctores con el mismo apellido salían en cualquier orden y la paginación podía repetirlos. `?ordering=` sigue funcionando. El esquema OpenAPI no cambia (Paso 50).
- `docs/e2e-guide.md` se verificó contra la API real, repitiendo cada request de la guía con un test de sondeo. Además de las rutas sin `/v1/` y de `no_show` en vez de `no-show` (también en los README), estaba desactualizada en otros puntos:
  - el login responde solo `access` y `refresh`, porque el rol va dentro del JWT;
  - `available-slots` es una lista sin paginar, con el offset de Chile, y su script del 6.3 se caía;
  - el cuerpo de una reserva tiene otra forma;
  - cancelar una cita completada responde otro mensaje y otro `code`;
  - otro doctor que confirma recibe 404, no 403;
  - decía que no hay registro público;
  - documentaba un `?ordering=` de citas que nunca existió (Paso 50).
- `0004_medical_note_protect` es un no-op en la base (`sqlmigrate` lo confirma): Django aplica `PROTECT` en Python, no en la FK de Postgres (Paso 49).
- Desactivar un horario (`doctors.services.deactivate_schedule`, el DELETE de la API) bloquea sus slots libres futuros en un UPDATE y deja los reservados, así que las citas siguen; cancelar una de ellas después bloquea su slot en vez de liberarlo. `0005_block_free_slots_of_inactive_schedules` hizo lo mismo con los horarios que ya estaban inactivos. `is_active` pasó a ser de solo lectura en la API (crear con `false` se ignora y el PATCH no lo cambia), y la señal se salta un horario creado inactivo desde el admin (Paso 41).
- `generate_slots_for_schedule` se salta cualquier momento en que el doctor ya tiene un slot no bloqueado, de cualquier horario, comparando rangos y no solo inicios: con 30 minutos de consulta, un horario 09:15–11:15 junto a una cita 10:00–10:30 solo abre 09:15 y 10:45. Sigue en dos queries, porque la búsqueda de los slots existentes ahora cubre toda la ventana del doctor y el traslape se compara en Python (Paso 41).
- Los horarios se crean o se desactivan, nunca se editan: la API saca `put` y `patch` de `http_method_names` (405). `doctors.services.create_schedule` valida antes de crear (`validate_schedule`: termina después de empezar y no se superpone con otro horario activo del doctor el mismo día; uno contiguo sí se acepta). La restricción de hora de inicio única pasó a ser parcial (`is_active = true`): antes, recrear un horario desactivado con la misma hora de inicio respondía 500. La señal genera cuatro semanas, como `generate_slots --days=28`, así que cada horario de las fábricas de test crea 64 slots en vez de 16 y la suite tarda más (Paso 42).
- `Doctor.consultation_duration` tiene un mínimo de 5 minutos (validador en el admin y `CheckConstraint` en la base): con 0 la generación de slots no avanzaba y, como `generate_slots` corre en cada arranque, habría colgado el boot de Render. `0007_raise_short_consultation_durations` sube a 5 las duraciones más cortas antes de que `0008` agregue la constraint, porque Postgres la verifica contra las filas existentes. El test de esa migración borra la constraint dentro de su transacción, ya que la base de tests la tiene (Paso 42).
- El acceso demo (`DemoDoctorLoginView`) solo abre la sesión de un doctor de `list_demo_doctors()`: licencia y email de `demo.py`, cuenta activa, `role=doctor`, sin `is_staff` ni `is_superuser` y sin contraseña utilizable, tal como lo crea `seed_demo`. Lo que va más allá de la licencia no lo pide el ADR: es defensa en profundidad (de la revisión de seguridad del PR #190), por si un admin le pone una licencia `DEMO-` a un doctor real o le da permisos de staff a una cuenta demo. Comparte el throttle `login` con el login web y `/api/v1/token/`; como `AnonRateThrottle` no limita a usuarios autenticados, a quien ya tiene sesión la vista lo manda a su página sin abrir otra, igual que la página de login. Fuera del PR quedan dos límites que no son nuevos: el cache del throttle es por proceso (LocMemCache) y gunicorn corre 2 workers, así que el límite real es de unos 10 intentos por minuto por IP (Paso 43).
- Tests menores que sugirió el code review del PR #190 (bajos, pendientes): que el diálogo de reserva en su ruta de error no muestre el aviso de demo, un tope de queries para el recuadro del login y el flag activo sin doctores demo (sin recuadro).
- La agenda (Paso 44) reemplaza el aviso de `/panel/`. `StaffRequiredMixin` desaparece: el panel es solo de doctores (`DoctorRequiredMixin`) y un admin que abre `/panel/` recibe 403, porque aterriza en el admin de Django. El menú del doctor muestra solo Agenda por ahora: el enlace a Horarios llega con su página en el Paso 47 (#176), para no apuntar a una ruta que todavía no existe. Cada fila todavía no abre la ficha de la cita: la ficha y sus acciones son el Paso 45 (#174).
- De la revisión del PR #191 (bajos, pendientes): "Mis citas" del paciente ordena solo por `slot__start_datetime`, y una cita cancelada y la nueva reserva del mismo slot empatan, así que su paginación puede repetir o saltarse una (la agenda ya desempata con `created_at`, `pk`). Un día que cruza de una página a otra de la agenda repite su título sin indicar que continúa. Los tests de la agenda calculan la fecha de hoy antes que la vista: una corrida justo a la medianoche de Chile podría fallar.

### Pendientes por decidir

- **Notas editables en el admin** (detectado en el Paso 49): `MedicalNoteInline` deja editar el contenido de una nota y borrarla, y `MedicalNoteAdmin` también las borra, aunque la API las trata como inmutables. Decidido: se resuelve en el Paso 46 (#175), junto con decidir si se aceptan notas en citas canceladas o futuras.
- **404 con `code: "error"`** (detectado en el Paso 50): un recurso que no existe responde `{"detail": "No Appointment matches the given query.", "code": "error"}`. `custom_exception_handler` toma el `code` de la excepción original (`Http404` de Django), que no tiene `default_code`, en vez del `NotFound` que DRF arma a partir de ella; con el `PermissionDenied` de Django pasaría lo mismo. Hallazgo bajo, para más adelante. Propuesta: leer el código del `ErrorDetail` de la respuesta (`not_found`, `permission_denied`) y documentarlo.
- **Citas sin `?ordering=`** (detectado en el Paso 50): `AppointmentViewSet` solo tiene `DjangoFilterBackend`, así que la API ignora el parámetro y lista de la reserva más nueva a la más antigua. La guía lo documentaba como si existiera; ahora dice cómo funciona. Propuesta: agregar `OrderingFilter` con `created_at` y `slot__start_datetime`, si un cliente lo necesita.
- **Cambiar la duración de consulta** (detectado en el Paso 41): desde el Paso 41 la generación no abre un slot que se traslape con otro no bloqueado del doctor. Si el admin cambia `consultation_duration`, los slots libres que ya existen, con la duración anterior, siguen ocupando sus horas y los nuevos no se abren hasta que esos pasen (hasta 28 días). Antes se creaban traslapados, con riesgo de doble reserva, así que es más seguro, pero el cambio tarda en verse. Propuesta, si hace falta: al guardar una duración distinta, bloquear los slots libres futuros del doctor y regenerarlos. Solo el admin cambia la duración.
