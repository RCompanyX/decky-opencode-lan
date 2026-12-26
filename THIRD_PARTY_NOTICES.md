# Third-party notices

## Decky Plugin Template

The build setup and manifest were adapted from
[commit `b75c4e9`](https://github.com/SteamDeckHomebrew/decky-plugin-template/tree/b75c4e98065dd05e8edf29b38c5b8766bdf1687d).
The template's BSD-3-Clause notice and disclaimer are retained at the end of
[LICENSE](LICENSE). The template included a placeholder contributor copyright
line; that placeholder was omitted, while the original Steam Deck Homebrew
copyright notice and license terms are retained.

## @decky/api 1.1.3

This library is maintained by the SteamDeckHomebrew Team and licensed under
LGPL 2.1. `dist/index.js` links the library code without modifying its source.
The ZIP includes the library license and corresponding source code in
`licenses/decky-api/`, along with the plugin code and build configuration at
the root. The plugin code remains under BSD-3-Clause. You may modify the ZIP
for your own use and reverse engineer it to debug modifications to the LGPL
library.

[Exact @decky/api source revision](https://github.com/SteamDeckHomebrew/loader-api/tree/d1b7f16070777a0ada939cbacd3606eeba0574f5)
and [npm package](https://registry.npmjs.org/@decky/api/-/api-1.1.3.tgz).
See the build instructions in the README to rebuild the plugin with a
modified version.

## qrcode.react 4.2.0

[Source](https://github.com/zpao/qrcode.react/tree/v4.2.0).
Bundled into `dist/index.js`. It includes Project Nayuki's QR code generator.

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

The Decky/Steam environment provides React, React DOM, and `@decky/ui` at
runtime. OpenCode is installed separately. None of these are redistributed in
the ZIP.
