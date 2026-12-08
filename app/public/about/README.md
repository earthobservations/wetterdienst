# Pictures of the About panels

The pictures in this folder are **not** under the MIT licence of the rest of the repository. Each is a file of
[Wikimedia Commons](https://commons.wikimedia.org/) under the free licence named below, resized and re-encoded as WebP
(a copy with changes; the original is at the address given). They are shown in the About panel of the tool they explain, with
their author, licence and source, and listed on the app's About page.

| Tool | Files | Licence | Author | Source |
| --- | --- | --- | --- | --- |
| Explorer | `explorer-453.webp`, `explorer-906.webp` | Public domain ([PD-user](https://commons.wikimedia.org/wiki/Template:PD-user)) | CambridgeBayWeather | [Stevenson screen exterior.JPG](https://commons.wikimedia.org/wiki/File:Stevenson_screen_exterior.JPG) |
| Radar | `radar-450.webp`, `radar-900.webp` | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) | Zonk43 | [Wetterradar Feldberg 12072015 1.JPG](https://commons.wikimedia.org/wiki/File:Wetterradar_Feldberg_12072015_1.JPG) |
| Heavy rainfall | `kostra-600.webp`, `kostra-1200.webp` | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | Das Robert | [Elbehochwasser Riesa Strehlaer Straße.jpg](https://commons.wikimedia.org/wiki/File:Elbehochwasser_Riesa_Strehlaer_Stra%C3%9Fe.jpg) |
| History | `history-600.webp`, `history-1200.webp` | Public domain ([PD-self](https://commons.wikimedia.org/wiki/Template:PD-self)) | Christoph Radtke | [Hohenpeißenberg Observatorium Wetterwarte.jpg](https://commons.wikimedia.org/wiki/File:Hohenpei%C3%9Fenberg_Observatorium_Wetterwarte.jpg) |

A CC BY-SA file stays under CC BY-SA, and a copy of it that you make must be too, with the author named and the changes indicated.

`../../scripts/about-images.json` records the same for each file (the original's address, the credit line, sizes and SHA-256 of the files);
`node scripts/about-images.mjs` checks it against the files and, with `--online`, against Commons.
