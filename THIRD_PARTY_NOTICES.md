# Avisos de terceros

## Decky Plugin Template

La infraestructura de compilación y el manifiesto se adaptaron a partir del
[commit `b75c4e9`](https://github.com/SteamDeckHomebrew/decky-plugin-template/tree/b75c4e98065dd05e8edf29b38c5b8766bdf1687d).
Su licencia BSD-3-Clause íntegra se conserva al final de [LICENSE](LICENSE).

## @decky/api 1.1.3

Biblioteca de SteamDeckHomebrew Team, bajo LGPL 2.1. `dist/index.js` enlaza
el código de la biblioteca sin modificar su fuente. El ZIP incluye la licencia
y el código fuente correspondiente de la biblioteca en `licenses/decky-api/`,
junto con el código del plugin y la configuración de compilación en la raíz.
El código del plugin sigue bajo BSD-3-Clause. Se permite modificar el ZIP para
uso propio y realizar ingeniería inversa para depurar modificaciones a la
biblioteca LGPL.

[Fuente exacta de @decky/api](https://github.com/SteamDeckHomebrew/loader-api/tree/d1b7f16070777a0ada939cbacd3606eeba0574f5)
y [paquete de npm](https://registry.npmjs.org/@decky/api/-/api-1.1.3.tgz).
Para recompilar el plugin con una versión modificada, consulta el apartado de
compilación del README.

## qrcode.react 4.2.0

[Fuente](https://github.com/zpao/qrcode.react/tree/v4.2.0).
Se compila dentro de `dist/index.js`. Incluye el generador de Project Nayuki.

```text
ISC License

Copyright (c) 2015, Paul O’Shannessy

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH
REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND
FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT,
INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM
LOSS OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR
OTHER TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR
PERFORMANCE OF THIS SOFTWARE.

This product bundles QR Code Generator, which is available under a
"MIT" license. For details, see src/third-party/qrcodegen.
```

```text
QR Code generator library (TypeScript)

Copyright (c) Project Nayuki.
https://www.nayuki.io/page/qr-code-generator-library

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

React, React DOM y `@decky/ui` los proporciona el entorno de Decky/Steam en
ejecución. OpenCode se instala por separado. Ninguno se redistribuye en el ZIP.
