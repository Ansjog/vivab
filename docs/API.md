# Så lämnar Vivab ut hämtdagarna

Adressökningen på vivab.se är en sida i kundportalen (EDP Future) och kräver
ingen inloggning. Det är inget officiellt API, så Vivab kan ändra det när som
helst. Så här såg det ut i december 2026.

| Kommun | Adress |
| --- | --- |
| Varberg | `https://minasidor.vivab.info/FutureWebVarberg/SimpleWastePickup` |
| Falkenberg | `https://minasidor.vivab.info/FutureWebFalken/SimpleWastePickup` |

| Anrop | Data | Svar |
| --- | --- | --- |
| `POST SearchAdress` | `searchText=Storgatan 1` | `{"Succeeded": true, "Buildings": ["Storgatan 1, VARBERG (123)"]}` |
| `GET GetWastePickupSchedule` | `address=(123)` | `RhServices`: varje kärl med **nästa** hämtning |
| `POST DownloadWastePickup` | `searchAdress=(123)` | PDF med **kommande** hämtningar per kärl |

- Helgflyttar syns i `NextWastePickup`: torsdagshämtningen den 24 december 2026
  stod som 2026-12-23.
- Storleken på kärlet kan saknas i Falkenberg och finns då bara i `BinType.Code`,
  till exempel `K140`.
- Slam har en vecka i stället för ett datum, till exempel `v18 Maj 2027`.
- PDF:en läses högst en gång per dag, eller när nästa hämtning har ändrats. Datum
  därifrån används bara när de stämmer med `NextWastePickup`. Annars visas bara
  nästa hämtning.
- PDF:en har alla tjänster efter varandra på samma sida: namn, `Tjänst: <ID>` och
  datum som `lör 26 dec 2026`. Den kan ha tjänster som ännu inte finns i
  `GetWastePickupSchedule`, till exempel kommande fyrfackskärl. De visas först när
  de finns där.
