# `Intl.DisplayNames` names retired region codes after the country that replaced them

A reverse lookup from an English country name to its ISO 3166-1 code, built by walking every two-letter code
through `new Intl.DisplayNames(['en'], { type: 'region' })`, maps some names to a code no other system uses.
`Intl` still names retired and reserved codes, and it gives them the current country's name: `UK` is "United
Kingdom", `DD` is "Germany", `SU` is "Russia", `YU` and `CS` are both "Serbia".

So the table's answer depends on the order the loop visits codes in:

- **Last one wins** (a `new Map(pairs)` built in alphabetical order): "United Kingdom" reads as `UK`, "Russia"
  as `SU` and "Serbia" as `YU`, because each retired code sorts after the current one.
- **First one wins**: fixes those, and breaks "Germany", which then reads as `DD`, since `DD` sorts before `DE`.

Neither order is right. Exclude the retired and reserved codes by name.

## The collisions

Measured with Node 24's ICU on 2026-11-29, every English name more than one code claims:

| Name | Current | Retired or reserved |
| --- | --- | --- |
| Curaçao | CW | AN |
| Burkina Faso | BF | HV |
| Benin | BJ | DY |
| Myanmar (Burma) | MM | BU |
| Congo - Kinshasa | CD | ZR |
| Serbia | RS | CS, YU |
| Germany | DE | DD |
| France | FR | FX |
| United Kingdom | GB | UK |
| Vanuatu | VU | NH |
| Zimbabwe | ZW | RH |
| Russia | RU | SU |
| Timor-Leste | TL | TP |
| Vietnam | VN | VD |
| Yemen | YE | YD |

Re-measure on an ICU upgrade, since the list comes from CLDR data:

```js
const names = new Intl.DisplayNames(['en'], { type: 'region' });
const byName = {};
for (let n = 0; n < 676; n++) {
  const code = String.fromCharCode(65 + Math.floor(n / 26), 65 + (n % 26));
  let name;
  try { name = names.of(code); } catch { continue; }
  if (name && name !== code) (byName[name] ??= []).push(code);
}
for (const [name, codes] of Object.entries(byName)) if (codes.length > 1) console.log(name, codes.join(' '));
```

`of()` returns the code itself for a code it does not know, which is why the loop drops `name === code`.

## Why it goes unnoticed

The forward direction is fine: `names.of('GB')` is "United Kingdom" and every display reads correctly. Only the
reverse table is wrong, and only for these fifteen names, so a test that checks "Germany" alone passes under
last-wins and one that checks "United Kingdom" alone passes under first-wins.
