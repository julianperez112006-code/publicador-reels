# Cómo renovar el acceso de Meta (cada ~90 días)

## Qué pasa
Los tokens de Página dicen "Caducidad: Nunca", pero Meta también lleva una
"Caducidad del acceso a datos" de unos 90 días. Cuando llega esa fecha, Meta
deja de dejar publicar aunque el token siga existiendo.

- Fecha exacta que mostró el Depurador de tokens (igual para cartas y café):
  1804478728 (formato Unix) = 7 de marzo de 2027, 11:05 p.m. hora de Colombia.
  Dato tomado el 7 de diciembre de 2026 (al agregar read_insights e instagram_manage_insights).
- Renovar a más tardar el 28 de febrero de 2027 (7 días antes).
- El programa avisará con una Issue desde el 21 de febrero de 2027 (14 días antes).
- Después de renovar, apuntar aquí la nueva fecha y sumar ~90 días.

## Cómo te avisa el programa (cuando esté hecho)
- 14 días antes de la fecha: abre una "Issue" en tu repositorio de GitHub.
  GitHub te manda un correo. Se abre una sola vez, no cada 30 minutos.
- Si Meta ya rechazó el acceso (error 190): abre la misma Issue con el
  título "RENOVAR ACCESO DE META" y deja de intentar publicar hasta que renueves.
- Revisa que tengas activadas las notificaciones por correo en GitHub:
  Settings > Notifications > Actions.

## Pasos para renovar (10 minutos)
1. Abre developers.facebook.com/tools/explorer
2. Aplicación de Meta: "Publicador Reels". Usuario o página: "Token de usuario".
3. Deja marcados los 8 permisos:
   pages_show_list, pages_read_engagement, pages_manage_posts,
   instagram_basic, instagram_content_publish, business_management,
   read_insights, instagram_manage_insights
   (los dos últimos son para las métricas diarias: vistas, alcance, guardados, compartidos)
4. "Generar token de acceso". Con el perfil Jü Lian, marca las DOS Páginas y
   las DOS cuentas de Instagram.
5. Abre el Depurador de tokens, pega ese token y usa "Ampliar token de acceso".
   Ese es el nuevo TOKEN_LARGO.
6. En el Explorador, con el token largo, consulta:
   me/accounts?fields=name,id,access_token
   Copia el access_token de cartas (TOKEN_CARTAS) y el de café (TOKEN_CAFE).
7. Comprueba en el Depurador que cada token de Página diga
   "Caducidad: Nunca" y fíjate en la nueva "Caducidad del acceso a datos".
8. Actualiza los dos valores en GitHub: repositorio > Settings >
   Secrets and variables > Actions, y reemplaza los secretos de cartas y café.
9. Actualiza tu archivo Documentos\secretos-publicador.txt.
10. Anota arriba la nueva fecha.
11. En GitHub, cierra la Issue "RENOVAR ACCESO DE META" o "Aviso: el acceso de
    Meta vence pronto". Si la dejas abierta, el programa no abre otra nueva
    la próxima vez.

Los secretos de GitHub que se cambian son META_TOKEN_CAFE y META_TOKEN_CARTAS.

## Reglas
- Nunca pegar tokens en el chat ni dentro del proyecto.
- Los IDs de Página e Instagram no cambian al renovar. Solo cambian los tokens.
