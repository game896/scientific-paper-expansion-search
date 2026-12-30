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
- Napravio sam probu u posebnoj bazi: kreće od radova Psychological Review iz 2020, ide po pola godine do danas samo preko novih izdanja časopisa, i proverava da li je stigla do poslednjeg broja. Posle toga sam je uklonio iz projekta, jer je pokazala da širenje preko časopisa radi.
- Rad sa izlaganja sam ranije tražio samo po naslovu, pa sam često dobijao tuđ rad na sličnu temu. Sada uzimam samo rad koji je napisao bar jedan od autora izlaganja i koji je dovoljno sličan izlaganju.
- Autori izlaganja služe samo za tu potvrdu. Oblast se i dalje širi preko referenci (unazad) i novih izdanja časopisa (unapred).
- Izlaganje za koje rad nije nađen tražim ponovo pri svakom pokretanju, jer rad često izađe tek posle konferencije.
- Nova izdanja časopisa se prate od dana prvog pokretanja, a u podešavanjima može da se zada i raniji datum. Ja sam zadao januar 2025, da odmah vidim kako širenje radi.
- Bazu sam napunio ispočetka po novim pravilima. Kad se dnevna Gemini kvota potroši, prikupljanje stane i sledeći put nastavi gde je stalo.
- Napravio sam stranicu sa analizom i sredio izgled svih stranica.
- Uklonio sam staro širenje preko ručno zadatih autora, jer se više ne koristi.

# Analiza baze

Stanje 30. decembra 2026, za period od januara 2025.

## Od koliko se krenulo i koliko je preuzeto

- Krenuo sam od 48 izlaganja sa konferencije EMPG 2026. Za 26 je nađen rad njihovih autora na istu temu.
- Ukupno je pregledano 720 radova, a u bazu je ušlo 240, što je 33%.
- Najviše radova je došlo iz novih izdanja časopisa (126), zatim iz referenci (88) i sa konferencije (26).
- Od radova koji nisu ušli, 204 nemaju apstrakt, a 221 nije dovoljno blizu temi konferencije. Preostalih 55 još nije ocenjeno, jer je prikupljanje pre toga stalo (zbog Gemini kvote ili zadate granice broja radova).

![Pregled: početak i izvori radova](slike/analiza-pregled.png)

## Radovi kroz vreme

Stubići pokazuju koliko radova u bazi je objavljeno u kom mesecu i odakle su došli, a linija ispod njih ukupan broj. Traka na dnu se prevlači, pa se tako prelazi i na starije godine.

![Radovi po datumu objavljivanja](slike/analiza-kroz-vreme.png)

## Časopisi

- Metrika je udeo prihvaćenih radova u svemu što je časopis objavio u delu perioda koji je pregledan. Ukupan broj radova dobijam iz OpenAlex-a.
- Psychometrika je pregledana cela: prihvaćeno je 106 od 196 radova (54%).
- Behavior Research Methods je pregledan do jula 2025: prihvaćen je 21 od 202 rada (10%). To je širi časopis, pa je manji udeo očekivan.
- Ostali časopisi su ušli preko referenci, a njihova nova izdanja još nisu pregledana.

![Udeo prihvaćenih radova po časopisima](slike/analiza-casopisi.png)

## Autori

Ista metrika važi za autore: koliko od svega što su objavili od 2025. imamo u bazi. Ostale radove tih autora samo brojim, ne preuzimam ih. Autori izlaganja su označeni sa „talk“.

![Udeo radova u bazi po autorima](slike/analiza-autori.png)

## Provera: Segedinac i Savić

Njihov rad MCAR-IITA je u bazi. Nađen je preko izlaganja sa konferencije i potvrđen preko autora, a imena nigde nisu upisana u kod. U OpenAlex-u se za sada vodi na Zenodu, a ne u časopisu.

![Stranica autora: Milan Segedinac](slike/autor.png)

## Mapa i pretraga

Na mapi su bliski autori blizu jedan drugom, a veća tačka znači više radova u bazi. Klizačem se bira koliko autora se prikazuje, a prekidačem se prelazi na radove.

![Mapa autora](slike/mapa.png)

Pretraga po značenju ređa radove, autore, časopise i pojmove po sličnosti sa upitom.

![Pretraga po značenju](slike/pretraga.png)

## Šta još nije urađeno

- Ručni pregled uzorka radova: da li su objavljeni i da li su zaista u temi.
- Pregled novih izdanja ostalih časopisa i preostalih referenci.
