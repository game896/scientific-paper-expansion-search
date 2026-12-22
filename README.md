# Dnevnik

- Istražio sam kako embedding može da predstavi radove, autore, časopise i pojmove u jednom prostoru, gde se povezanost računa kao sličnost.
- Radove preuzimam iz OpenAlex-a na osnovu ručnog početnog skupa: opis oblasti, autori, radovi i ključne reči.
- Pretraga autora po imenu je ponekad nalazila pogrešan profil, pa sam za početne autore zadao tačan OpenAlex ID.
- Probao sam jedan prag sličnosti sa opisom oblasti, ali nije razdvajao šum od pravih radova, pa sam uveo dva praga, a srednje slučajeve presuđuje Gemini.
- Gemini iz prihvaćenih radova izvlači pojmove i piše kratke opise autora i časopisa.
- Oblast se sama širi preko autora koji se pojave u više prihvaćenih radova.
- Zapise čuvam u Chromi kao tekst, vektor i podatke za prikaz, bez sačuvanih veza.
- Naišao sam na ograničenje besplatnog Gemini nivoa (oko 100 embeddinga u minuti), pa program sam usporava.
- Napravio sam stranicu za pretragu po značenju, sa rezultatima rangiranim po sličnosti.
- Za tačne upite (autor po imenu, radovi autora) koristim pomoćni fajl sa evidencijom prikupljanja (state.json), jer u Chromi nema veze autor–rad, a autori bez opisa u njoj ne postoje. Za ovaj obim je dovoljno; za veći bi bila bolja mala SQLite tabela autora i autorstva.
- Napravio sam stranicu autora: tačan spisak njegovih radova i najbliži autori i radovi po značenju.
- Imena autora ujednačavam samo pri prikazu (bez kvačica, mala slova, ista crtica), a baza ostaje neizmenjena. Autori sa istim ujednačenim imenom prikazuju se kao jedan, sa zbirom radova; mana je što se tako mogu spojiti dve različite osobe istog imena.
- Napravio sam mapu autora: položaj po sličnosti opisa (UMAP), linije ka tri najbliža autora po značenju, a veličina tačke je broj autorovih radova u bazi.
- Početak sam promenio na konferenciju EMPG 2026: izlaganja preuzimam iz Indico izvoza, a za svako izlaganje uzimam najbliži objavljeni rad. Stari početni skup sam premestio u poseban folder.
- Relevantnost sada računam kao prosek sličnosti sa tri najbliža apstrakta izlaganja, a rad bez apstrakta ne ulazi.
- Oblast se širi preko referenci prihvaćenih radova, najviše dva koraka unazad.
- Za OpenAlex sam dodao API ključ, jer je besplatna dnevna kvota bez ključa brzo potrošena.
- Beležim selektivnost: koliko radova je svaki izvor doneo i koliko ih je ušlo.
- Reference vode samo ka starijim radovima, pa sam dodao praćenje novih izdanja časopisa koji već imaju bar tri prihvaćena rada.
- Izlaganja pretražujem samo jednom, jer su ponovne pretrage donosile nevezane novije radove.
- Na mapu sam dodao radove i klizač: za autore po broju radova, za radove po oceni relevantnosti.
- Za probu sam hteo Journal of Mathematical Psychology, ali u OpenAlex-u ima apstrakt za samo 8 od 81 rada iz 2020, pa sam uzeo Psychological Review.
- Napravio sam probu u posebnoj bazi: kreće od radova Psychological Review iz 2020, ide po pola godine do danas samo preko novih izdanja časopisa, i proverava da li je stigla do poslednjeg broja. Tok i rezultat se vide na stranici Trial.

