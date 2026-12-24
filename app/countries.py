"""Countries with Italian name, region and MSCI-style area (Sviluppati / Emergenti / Altri mercati)."""
import re

from .readers import norm

UNKNOWN = "ND"
NOWHERE = "XX"  # gold, bitcoin, cash: no country by nature, while UNKNOWN means that the data is missing
# ISO3 | names used by data providers | Italian name
_T = {
    ("Nord America", "Sviluppati"): "USA|United States/United States of America|Stati Uniti;CAN|Canada|Canada",
    ("Europa", "Sviluppati"): "GBR|United Kingdom|Regno Unito;CHE|Switzerland|Svizzera;FRA|France|Francia;"
        "DEU|Germany|Germania;NLD|Netherlands|Paesi Bassi;ESP|Spain|Spagna;ITA|Italy|Italia;SWE|Sweden|Svezia;"
        "DNK|Denmark|Danimarca;FIN|Finland|Finlandia;BEL|Belgium|Belgio;LUX|Luxembourg|Lussemburgo;"
        "NOR|Norway|Norvegia;IRL|Ireland|Irlanda;AUT|Austria|Austria;PRT|Portugal|Portogallo;JEY|Jersey|Jersey;"
        "GGY|Guernsey|Guernsey;IMN|Isle of Man|Isola di Man;MLT|Malta|Malta",
    ("Giappone", "Sviluppati"): "JPN|Japan|Giappone",
    ("Pacifico ex Giappone", "Sviluppati"): "AUS|Australia|Australia;HKG|Hong Kong|Hong Kong;SGP|Singapore|Singapore;"
        "NZL|New Zealand|Nuova Zelanda;MAC|Macao/Macau|Macao",
    ("Medio Oriente", "Sviluppati"): "ISR|Israel|Israele",
    ("Asia emergente", "Emergenti"): "CHN|China|Cina;TWN|Taiwan/Taiwan, Province of China|Taiwan;"
        "KOR|Korea, Republic of/Korea (South)/South Korea/Korea|Corea del Sud;IND|India|India;IDN|Indonesia|Indonesia;"
        "THA|Thailand|Thailandia;MYS|Malaysia|Malaysia;PHL|Philippines|Filippine",
    ("America Latina", "Emergenti"): "BRA|Brazil|Brasile;MEX|Mexico|Messico;CHL|Chile|Cile;PER|Peru|Perù;COL|Colombia|Colombia",
    ("Europa emergente", "Emergenti"): "POL|Poland|Polonia;GRC|Greece|Grecia;HUN|Hungary|Ungheria;"
        "CZE|Czech Republic/Czechia|Repubblica Ceca/Cechia;TUR|Turkey/Türkiye|Turchia",
    ("Medio Oriente", "Emergenti"): "SAU|Saudi Arabia|Arabia Saudita;ARE|United Arab Emirates|Emirati Arabi Uniti;"
        "QAT|Qatar|Qatar;KWT|Kuwait|Kuwait",
    ("Africa", "Emergenti"): "ZAF|South Africa|Sudafrica;EGY|Egypt|Egitto",
    ("Africa", "Altri mercati"): "ZMB|Zambia|Zambia;NGA|Nigeria|Nigeria;MAR|Morocco|Marocco;KEN|Kenya|Kenya",
    ("Europa emergente", "Altri mercati"): "RUS|Russian Federation/Russia|Russia;ROU|Romania|Romania;KAZ|Kazakhstan|Kazakistan;CYP|Cyprus|Cipro",
    ("America Latina", "Altri mercati"): "ARG|Argentina|Argentina;PAN|Panama|Panama;URY|Uruguay|Uruguay;PRI|Puerto Rico|Porto Rico",
    ("Asia emergente", "Altri mercati"): "VNM|Vietnam/Viet Nam|Vietnam;PAK|Pakistan|Pakistan;BGD|Bangladesh|Bangladesh",
    ("Centri offshore", "Altri mercati"): "CYM|Cayman Islands|Isole Cayman;BMU|Bermuda|Bermuda;VGB|Virgin Islands, British/British Virgin Islands|Isole Vergini Britanniche",
}
COUNTRIES = {UNKNOWN: {"name": "Non classificato", "region": "Non classificato", "area": "Non classificato"},
             NOWHERE: dict.fromkeys(("name", "region", "area"), "Senza Paese: materie prime, cripto e liquidità")}
_BY_NAME = {}
for (_region, _area), _rows in _T.items():
    for _r in _rows.split(";"):
        _iso, _en, _it = _r.split("|")
        COUNTRIES[_iso] = {"name": _it.split("/")[0], "region": _region, "area": _area}
        for _n in [_iso] + _en.split("/") + _it.split("/"):
            _BY_NAME[norm(_n)] = _iso
_BY_NAME[norm("European Union")] = UNKNOWN

ISO2 = dict(IT="ITA", US="USA", DE="DEU", FR="FRA", NL="NLD", ES="ESP", GB="GBR", CH="CHE", AT="AUT", BE="BEL", FI="FIN",
            SE="SWE", DK="DNK", NO="NOR", PT="PRT", GR="GRC", JP="JPN", CA="CAN", AU="AUS")
CURRENCY = dict(HKD="CHN", CNY="CHN", CNH="CHN", TWD="TWN", KRW="KOR", INR="IND", IDR="IDN", THB="THA", MYR="MYS",
                PHP="PHL", BRL="BRA", MXN="MEX", CLP="CHL", COP="COL", PEN="PER", ZAR="ZAF", SAR="SAU", AED="ARE",
                QAR="QAT", KWD="KWT", PLN="POL", HUF="HUN", CZK="CZE", TRY="TUR", EGP="EGY")

EM_ASIA = {k for k, v in COUNTRIES.items() if v["region"] == "Asia emergente" and v["area"] == "Emergenti"}
EM_LATAM = {k for k, v in COUNTRIES.items() if v["region"] == "America Latina" and v["area"] == "Emergenti"}
EM = {k for k, v in COUNTRIES.items() if v["area"] == "Emergenti"}


def code(name):
    return _BY_NAME.get(norm(name), UNKNOWN)


def code_in_text(text):
    """Country named inside a fund name, e.g. 'Xtrackers MSCI Brazil UCITS ETF'."""
    words = " " + re.sub(r"[^a-z]+", " ", text.lower()) + " "
    return next((k for n, k in _BY_NAME.items() if len(n) > 3 and f" {n} " in words), UNKNOWN)
