Historie ukazuje, co se dělo s meteorologickou stanicí za dobu její existence: mohla být přejmenována, změnit provozovatele, být přemístěna, mít vyměněné přístroje nebo projít obdobími chybějících dat. Každá změna je záznam s časovou značkou.

Historie je dostupná jen pro pozorovací síť DWD, Německé meteorologické služby. Vyber rozlišení a datovou sadu pro filtrování stanic a pak vyber jednu nebo více stanic. K dispozici je pět sekcí: název (názvy stanice a provozovatele), parametr (co se měřilo, v čase), zařízení (přístroje a metody), geografie (poloha a výška) a chybějící data (mezery v záznamu).

## Příklad

Hamburg-Fuhlsbüttel je stanice DWD 01975: [otevři její historii](/history?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&stations=01975) pro denní klimatický souhrn a čti její sekce jednu po druhé.

## Otázky

### Proč má stanice historii?

Stanice se za dobu své existence mění a historie je to, co o tom poskytovatel zveřejňuje. Je to místo, kam se podívat, když má řada skok, který počasí nevysvětluje.

### Které stanice ji mají?

Dnes ji zveřejňuje jen pozorovací síť DWD. Požadavek na jinou síť dostane odpověď, že to není implementováno.

### Mohu stejná data číst z kódu?

Ano. Stránka si je vyžádá od REST API jako `GET /api/history`; viz [Historie stanice](/docs/usage/station_history).
