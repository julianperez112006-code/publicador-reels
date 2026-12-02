# Bucket de R2 para el publicador y prueba con borradores

Se usa la cuenta de Cloudflare que ya tiene R2, pero con un **bucket NUEVO**.
**No se toca el bucket de las fotos de la carta** ni sus llaves, ajustes o reglas.
(El plan gratis de R2, 10 GB, es para toda la cuenta: lo comparten los dos.)

## 1. En Cloudflare (dash.cloudflare.com > R2 object storage)
1. **Create bucket**. Nombre: `publicador-videos`. Clase de almacenamiento: **Standard**.
2. Entra al bucket NUEVO > **Settings** > **Public Development URL** > **Enable** > escribe `allow` > **Allow**.
   Copia la dirección `https://pub-....r2.dev` (cada bucket tiene la suya: que sea la del nuevo).
3. En el mismo bucket > **Settings** > **Object Lifecycle Rules** > **Add rule**: borrar objetos a los **3 días**.
   Comprueba que estás en el bucket nuevo.
4. Vuelve a la página principal de R2 > **Account Details** > **API Tokens** > **Manage** >
   **Create Account API token**:
   - Nombre: `publicador`.
   - Permiso: **Object Read & Write**.
   - Aplicar **solo a buckets específicos** y elegir únicamente `publicador-videos`.
   - Vencimiento: sin vencimiento (si lo pregunta).
5. Copia **Access Key ID** y **Secret Access Key** (la secreta se muestra una sola vez) y el **Account ID**.

## 2. En GitHub (Settings > Secrets and variables > Actions > New repository secret)
| Nombre | Valor |
|---|---|
| `R2_ACCOUNT_ID` | el Account ID (32 letras y números) |
| `R2_ACCESS_KEY_ID` | Access Key ID |
| `R2_SECRET_ACCESS_KEY` | Secret Access Key |
| `R2_BUCKET` | `publicador-videos` |
| `R2_PUBLIC_URL` | `https://pub-....r2.dev` del bucket nuevo |

## 3. Video de prueba
En Dropbox, dentro de `Aplicaciones/publicador-reels-julian/`, crea la carpeta `prueba` y **copia**
(no muevas) un video vertical cualquiera. No necesita .txt. La carpeta `prueba` nunca se publica.

## 4. Ejecutar
GitHub > **Actions** > **Prueba de Buffer (borradores)** > **Run workflow**. Tarda unos minutos.
Al final del log sale **RESULTADO** y **CONCLUSIÓN**.

Crea 5 borradores: 1 de control con el enlace de Dropbox (café, TikTok) y 4 con el de R2
(TikTok y YouTube de cada marca). Si algo no quedara como borrador, la prueba lo borra y se detiene.

## 5. Limpiar
En publish.buffer.com (cuenta de café y cuenta de cartas) > **Drafts**: borra los que dicen
`PRUEBA BORRADOR`. **No les des a publicar.** El video copiado a R2 se borra solo con la regla de 3 días.
