# Decky OpenCode LAN

Plugin independiente para abrir OpenCode Web desde Steam Deck en una red local
de confianza. Proyecto no afiliado a Decky Loader, Valve ni Anomaly.

Desde el menú de acceso rápido (QAM) puedes encender un servidor dedicado,
generar un QR para abrir OpenCode Web en el móvil y apagar el servidor al
terminar. Cerrar el QAM oculta los secretos y deja el servidor encendido.

## Requisitos

- Steam Deck con Decky Loader compatible con su API de frontend v2 y backend
  Python 3.11 o posterior; el plugin se ejecuta como usuario de SteamOS.
- Binario nativo de OpenCode V2 instalado y configurado en esa cuenta. El
  servidor usa su configuración y datos habituales; el plugin no copia
  credenciales ni gestiona suscripciones. Un ejecutable que depende de un PATH
  interactivo o lanza otro proceso puede requerir usar el binario nativo.
- Una IPv4 privada de Wi-Fi o Ethernet y conectividad entre la Deck y el móvil.
  El aislamiento de clientes de algunas redes impide la conexión.

## Instalación y uso de prueba

1. Construye el ZIP indicado abajo o consigue una copia de quien lo haya
   compilado. Comprueba el archivo `.sha256` junto al ZIP.
2. Usa la opción de instalación desde URL en los ajustes de Decky, si tu
   versión la ofrece, con una URL de descarga accesible solo desde tu red de
   confianza. Si la versión admite despliegue manual, extrae el ZIP y copia la
   carpeta `decky-opencode-lan` completa al directorio efectivo de plugins
   de Decky (habitualmente `~/homebrew/plugins/`); utiliza el método oficial
   de tu versión para gestionar permisos y recargar Decky. Consulta la
   [guía de Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader#-getting-started).
3. En modo Gaming, abre **… → Decky → Decky OpenCode LAN**. Si no detecta
   OpenCode, abre **Configuración** e introduce la ruta absoluta. El puerto
   inicial es 4096 y se puede cambiar con el servidor apagado.
4. Comprueba la interfaz y la IP mostradas, activa **Servidor** y pulsa
   **Generar QR de acceso**. Escanéalo con la cámara del teléfono y abre el
   enlace en el navegador. Si ha caducado o ya se usó, genera otro. Si la
   versión no admite emparejamiento, usa **Mostrar acceso manual** y revela
   la contraseña solo cuando tengas que introducirla.
5. Al terminar, apaga el servidor desde el mismo interruptor. Puedes
   desinstalar el plugin desde los ajustes de Decky; no borra OpenCode, sus
   datos ni las sesiones.

## Alcance y seguridad

- El plugin usa `opencode serve`, con autenticación V2 comprobada primero en
  loopback y luego en el servidor real. No reconfigura el servicio compartido
  de la TUI y solo detiene su propio proceso. Si desaparece la dirección
  seleccionada, detiene ese proceso; no cambia de red automáticamente.
- OpenCode puede acceder a archivos, ejecutar herramientas y usar los modelos
  configurados en SteamOS. Utilízalo solo en una red privada de confianza:
  HTTP no cifra la sesión. No hay acceso remoto, túneles ni inicio automático.
  El plugin no puede determinar si una red es de confianza.
- El QR se genera localmente. Su enlace es de un solo uso y caduca; la
  sesión del navegador es independiente. Ocultar el QR o generar otro no
  revoca un enlace emitido. La contraseña del servidor dedicado se cambia
  en cada arranque y solo se conserva en un archivo privado de recuperación
  mientras el servidor está activo.
- No se incluye soporte para OpenCode V1. Web con inicio manual es el
  respaldo para versiones V2 sin un emparejamiento compatible.

## Compilación y pruebas

Entorno comprobado en Linux: Node.js 22.24.0, pnpm 9.15.9 y Python 3.14.10.

```sh
pnpm install --frozen-lockfile --ignore-scripts
pnpm run typecheck
pnpm test
pnpm run package
```

`pnpm run package` deja el ZIP y su SHA-256 en `artifacts/`. El ZIP contiene
también el código y los archivos de compilación para reproducir el bundle.
Para usar una versión modificada de `@decky/api`, compila su fuente bajo
`licenses/decky-api/` (el ZIP incluye el `tsconfig.json` original), instala
ese paquete local en lugar de la dependencia de npm y recompila con
`pnpm run build`. Consulta [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

La prueba opcional del protocolo usa solo loopback y un perfil temporal.
No usa las sesiones ni las credenciales de la instalación normal:

```sh
python3 tests/opencode_smoke.py /ruta/al/binario/opencode
```

**Comprobado en hardware:** el usuario confirmó que OpenCode Web abre al
escanear el QR en una Steam Deck con SteamOS 3.9.10, Decky 4.0.0 y OpenCode 2.4.4.
Queda por comprobar la navegación completa con mando, Android e iOS por
separado, los proveedores conectados en la consola, la suspensión, el cambio
de Wi-Fi y la convivencia con la TUI real.

## Referencias

- [Plantilla oficial de Decky, revisión de base](https://github.com/SteamDeckHomebrew/decky-plugin-template/tree/b75c4e98065dd05e8edf29b38c5b8766bdf1687d)
- [OpenCode Web](https://opencode.ai/docs/cli/web/) y [API de OpenCode](https://opencode.ai/docs/build/api/#tag-server)
- [OpenCode #54871: formato del QR de la CLI](https://github.com/anomalyco/opencode/issues/54871)
  y [#53710: `pair --url` y la selección del servidor](https://github.com/anomalyco/opencode/issues/53710)

La licencia del proyecto y la de la plantilla se conservan en [LICENSE](LICENSE).
