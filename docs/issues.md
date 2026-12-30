# Known issues

## Dead British Library catalogue links { #bl-permalinks }

After the October 2023 cyber-attack
[the British Library](common/libraries.md#BL) replaced its catalogues.
All `explore.bl.uk` permalinks redirect to the new catalogue, which responds with HTTP 400.
The records themselves were not removed and only the links need to be replaced.

### Replacement algorithm

The new main catalogue keeps the old system number inside the record id:

```
https?://explore.bl.uk/BLVU1:LSCOP-ALL:BLL01NNNNNNNNN
→ https://catalogue.bl.uk/nde/fulldisplay?docid=alma99NNNNNNNNN0109251&vid=44BL_MAIN:BLL01_NDE
```

```sh
sed -i -E 's#https?://explore\.bl\.uk/BLVU1:LSCOP-ALL:BLL01([0-9]{9})#https://catalogue.bl.uk/nde/fulldisplay?docid=alma99\10109251\&vid=44BL_MAIN:BLL01_NDE#g' FILE
```

### Missing entries

Two records from [the list of missing entries](bib/missing.md) are absent from the new catalogue.
Both were already flagged as problematic before the migration:

| Year | Item | Old id | Previous remark |
|---|---|---|---|
| 184- | Hazard, _La polka, enseignée sans maitre…_ | `BLL01001628121` | reported missing as of April 2023 |
| 1871 | Oskar Guttmann, _Grundsätze der ästhetischen Bildung des menschlichen Körpers…_ | `BLL01001548753` | reported desideratum as of 2023-04 |

These links should either be removed or
replaced with a plain-text mention that the British Library no longer lists the item.

### Digitised copies

43 entries link to the British Library in their `url` field because the library used to serve scans of them.
The BL viewer no longer works.
The library has been asked whether the scans are going to be brought back online.

All remaining `explore.bl.uk` links in `bib/` are such `url` fields:

```sh
rg -n 'explore\.bl\.uk' bib
```
