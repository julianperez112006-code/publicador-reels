# Disparador de cada hora (cron-job.org)

## Por qué hace falta
El cron de GitHub no es puntual: GitHub dice que puede atrasarse cuando hay mucha carga y que
algunas ejecuciones se pueden descartar. El 30/11/2026, con el cron puesto cada hora, en unas
19 horas salió **una sola** ejecución programada, y la limpieza de las 4 a.m. no salió.

Solución: [cron-job.org](https://cron-job.org) (gratis) le pide a GitHub cada hora que ejecute el
programa. El cron de GitHub queda como respaldo cada 2 horas. cron-job.org tampoco garantiza
puntualidad exacta, pero te avisa por correo cuando una llamada falla.

Si llegan dos disparos casi juntos, no se publica doble (ver "Protección" abajo).

---

## Paso 1. Crear el token de GitHub (permiso mínimo)
**Nunca lo pegues en un chat, ni en el proyecto.** Solo va en cron-job.org y en tu archivo de secretos.

1. Entra a https://github.com con tu cuenta.
2. Arriba a la derecha, clic en tu foto > **Settings**.
3. Menú de la izquierda, abajo del todo: **Developer settings**.
4. **Personal access tokens** > **Fine-grained tokens**.
5. Botón **Generate new token** (si pide contraseña o código, ponlo).
6. Llena:
   - **Token name:** `disparador-cron-job`
   - **Expiration:** `Custom` y elige **30 de noviembre de 2027** (igual que las llaves de Buffer,
     así los renuevas el mismo día). Si no te deja, elige la fecha más lejana y ponte una alarma
     en el celular 15 días antes.
   - **Resource owner:** tu usuario.
7. **Repository access:** marca **Only select repositories** y en la lista elige solo
   `publicador-reels`.
8. **Permissions** > permisos del repositorio (**Repository permissions**; puede estar detrás de un
   botón **Add permissions**) > **Actions** > **Read and write**.
   `Metadata: Read-only` se agrega solo. **No marques nada más.**
9. Clic en **Generate token** (si sale una ventana de confirmación, confirma).
10. Copia el token (empieza por `github_pat_`). GitHub lo muestra **una sola vez**.
    Guárdalo en Documentos\secretos-publicador.txt.

Qué puede hacer quien tenga ese token, solo en este repositorio: ejecutar, cancelar y repetir
workflows, activarlos o desactivarlos, ver y borrar el historial y los logs. No incluye leer tus
secretos ni cambiar el código. Si crees que se filtró: en esa misma pantalla, bórralo y crea otro.

---

## Paso 2. Crear la cuenta en cron-job.org
1. Entra a https://console.cron-job.org/signup
2. Regístrate con tu correo (usa uno que sí revises: ahí llegan los avisos de fallo).
3. Abre el correo de confirmación e inicia sesión en https://console.cron-job.org/login
4. Recomendado: en **Settings**, activa la verificación en dos pasos (la cuenta guardará tu token).

Los nombres de abajo son los de la página en inglés (menú **Language** si la ves en otro idioma).

---

## Paso 3. Crear el trabajo de cada hora (primero en modo prueba)
Menú **Cronjobs** > **Create cronjob**. Tiene pestañas **Common**, **Notifications** y **Advanced**.

### Pestaña Common
- **Title:** `Publicar Reels`
- **URL** (copia completa, en una sola línea):
  ```
  https://api.github.com/repos/julianperez112006-code/publicador-reels/actions/workflows/publicar.yml/dispatches
  ```
- **Enable job:** encendido.
- **Save responses in job history:** encendido.
- **Execution schedule:** al final de esa sección hay un campo **Crontab expression**. Escribe:
  ```
  2 * * * *
  ```
  (cada hora en el minuto 2).

### Pestaña Notifications
- Marca **execution of the cronjob fails** y en **Notify after** pon `2`
  (avisa tras 2 fallos seguidos).
- Marca **execution of the cronjob succeeds after it failed before**.
- Marca **the cronjob will be disabled because of too many failures** (muy importante).
- En **Notify via...** deja **all notification channels** (incluye tu correo).

### Pestaña Advanced
En **Headers**, pulsa **Add** cuatro veces y llena **Key** y **Value**:

| Key | Value |
|---|---|
| `Authorization` | `Bearer ` + tu token (la palabra Bearer, **un espacio** y el token) |
| `Accept` | `application/vnd.github+json` |
| `X-GitHub-Api-Version` | `2026-03-10` |
| `Content-Type` | `application/json` |

Más abajo:
- **Time zone:** `America/Bogota`
- **Request method:** `POST`
- **Request body** (esta es la de **prueba**, no publica nada):
  ```
  {"ref":"main","inputs":{"simulacro":"1","origen":"externo"}}
  ```

### Probar
1. Pulsa **Test run** > **Start test run**.
2. Debe salir **Successful**, con código `200` (o `204`).

| Si sale | Revisa |
|---|---|
| 401 | El token está mal copiado o vencido, o falta `Bearer ` delante. |
| 403 o 404 | La URL, o el token no tiene `publicador-reels` con **Actions: Read and write**. |
| 422 | El Request body no está copiado exactamente. |

3. En GitHub > **Actions** debe aparecer una ejecución nueva llamada **Simulacro**.

### Pasar a modo real
Cambia el **Request body** por este:
```
{"ref":"main","inputs":{"origen":"externo"}}
```
y pulsa **Create** (o **Save**). Desde ahora publica de verdad.
No uses **Test run** otra vez salvo que quieras publicar ya los videos que estén vencidos.

---

## Paso 4. Crear el trabajo de la limpieza de las 4 a.m.
**Create cronjob** otra vez, igual que el paso 3, cambiando solo:
- **Title:** `Limpiar publicados`
- **URL:**
  ```
  https://api.github.com/repos/julianperez112006-code/publicador-reels/actions/workflows/limpiar.yml/dispatches
  ```
- **Crontab expression:** `0 4 * * *` (con **Time zone** `America/Bogota`)
- **Request body:**
  ```
  {"ref":"main"}
  ```
Mismos encabezados, método y notificaciones. **No le des Test run**: borraría ya lo que haya en
`publicados`.

---

## Paso 5. Comprobar que quedó funcionando
- Después del siguiente minuto :02, en GitHub > **Actions** debe aparecer **Cada hora (cron-job.org)**.
- Las de **Respaldo (cron de GitHub)** pueden salir tarde o no salir: es normal.
- Al día siguiente, comprueba que **Limpiar publicados** corrió hacia las 4:00.
- En cron-job.org, cada trabajo muestra su **History** con el resultado de cada llamada.

cron-job.org confirma que **GitHub recibió la orden**, no que el video se publicó.
Eso lo dicen el log de GitHub y las Issues.

---

## Minutos gratis de GitHub (revisar a la semana)
El repositorio es privado y el plan Free incluye cerca de 2.000 minutos de Actions al mes.
Contando 1 minuto por revisión vacía: cada hora son unos 720 al mes, el respaldo hasta 360 y las
limpiezas unos 60. Publicar videos suma varios minutos por video.

**Si se acaban y no hay medio de pago, GitHub bloquea Actions y no se publica nada.**
Mira el consumo en https://github.com/settings/billing . Si a mitad de mes llevas más de la mitad,
en `.github/workflows/publicar.yml` cambia `37 */2 * * *` por `37 */4 * * *` (respaldo cada 4 horas).

---

## Protección contra publicar dos veces
1. GitHub solo deja correr una ejecución a la vez (`concurrency`); las demás esperan turno.
2. Antes de publicar, el programa crea en Dropbox un candado por video (carpeta `candados`).
   Dropbox solo deja que una ejecución lo cree. Después, esa ejecución confirma que el video sigue
   en la cola.
3. Si una ejecución se corta a mitad, el video **no se republica**: tras 45 minutos pasa a
   `revisar` y te llega una Issue para que mires las redes.

No toques la carpeta `candados`. Normalmente está vacía.
La protección no detecta el mismo video subido dos veces como dos archivos distintos.

---

## Renovar el token (noviembre 2027)
1. Repite el paso 1 para crear uno nuevo (o usa **Regenerate token** en el viejo).
2. En cron-job.org, en **los dos** trabajos > **Advanced** > cambia el valor de `Authorization`.
3. En el trabajo de cada hora, cambia un momento el body al de prueba, haz **Test run**,
   y vuelve a dejar el body real.
