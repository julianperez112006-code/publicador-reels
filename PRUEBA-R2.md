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

Crea 4 borradores (TikTok y YouTube de cada marca) igual que el publicador, comprueba que Buffer lea
el video de R2 y guarde la marca de **generado con IA**, y borra esos borradores.
Si algo no quedara como borrador, la prueba lo borra y se detiene.

## 5. Limpiar
La prueba borra sus borradores. Si el log dice `NO PUDE BORRAR`, bórralo en publish.buffer.com >
**Drafts** (dice `PRUEBA BORRADOR`). **No les des a publicar.** El video copiado a R2 se borra solo
con la regla de 3 días.
