# eSpeak NG

misaki phonemizes English words its lexicons lack, and all of Spanish,
French, Hindi, Italian and Portuguese, with [eSpeak NG](https://github.com/espeak-ng/espeak-ng)
1.52.0. Its library and data come with
[espeakng-loader](https://github.com/thewh1teagle/espeakng-loader) 0.2.4,
which builds them from eSpeak NG's source unmodified (in this archive,
`espeakng_loader/` in `bin/_internal/`; on Haiku, the `espeakng_loader_python3.14`
package from hpkg.subtitld.org). The Linux archive's library is compiled by
this add-on's build instead (tools/build_espeak.sh), from the same commit
(4870adfa25b1a32b4361592f1be8a40337c58d6c, tag 1.52.0) with the same options,
because the wheel's needs a newer glibc than the add-on supports.

eSpeak NG is released under the GNU General Public License, version 3 or
later (`COPYING`); its Windows `getopt` under the 2-clause BSD licence
(`COPYING.BSD2`), its Unicode data under the Unicode licence (`COPYING.UCD`),
and parts under the Apache License 2.0 (`COPYING.APACHE`).

Source: the 1.52.0 release of eSpeak NG,
https://github.com/espeak-ng/espeak-ng/releases/tag/1.52.0, and the build
scripts of espeakng-loader 0.2.4 at
https://github.com/thewh1teagle/espeakng-loader. A copy of the eSpeak NG
source this add-on's Haiku build uses is at
https://hpkg.subtitld.org/sources/espeak-ng-1.52.0-src.tgz. On request to the
Subtitld project (https://github.com/Subtitld), we provide the corresponding
source for three years from the release of this archive.
