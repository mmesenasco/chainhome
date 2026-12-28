"""Cities to show the weather for: name, latitude, longitude."""

CITIES = [tuple(line.split(",")) for line in """
Torino,45.07,7.69|Asti,44.90,8.21|Alessandria,44.91,8.61|Tortona,44.90,8.87|Cuneo,44.39,7.55
Novara,45.45,8.62|Vercelli,45.32,8.42|Biella,45.57,8.05|Verbania,45.92,8.55|Aosta,45.74,7.32
Genova,44.41,8.93|Savona,44.31,8.48|Imperia,43.89,8.03|La Spezia,44.11,9.83|Milano,45.46,9.19
Pavia,45.19,9.16|Lodi,45.31,9.50|Cremona,45.13,10.02|Bergamo,45.70,9.67|Brescia,45.54,10.22
Como,45.81,9.09|Lecco,45.86,9.39|Varese,45.82,8.83|Sondrio,46.17,9.87|Mantova,45.16,10.79
Piacenza,45.05,9.70|Parma,44.80,10.33|Reggio Emilia,44.70,10.63|Modena,44.65,10.93
Bologna,44.49,11.34|Ferrara,44.84,11.62|Ravenna,44.42,12.20|Rimini,44.06,12.57|Verona,45.44,10.99
Vicenza,45.55,11.55|Padova,45.41,11.88|Venezia,45.44,12.32|Treviso,45.67,12.24|Belluno,46.14,12.22
Trento,46.07,11.12|Bolzano,46.50,11.35|Udine,46.06,13.24|Trieste,45.65,13.77|Firenze,43.77,11.25
Pisa,43.72,10.40|Livorno,43.55,10.31|Lucca,43.84,10.50|Siena,43.32,11.33|Grosseto,42.76,11.11
Perugia,43.11,12.39|Ancona,43.62,13.51|Roma,41.90,12.50|Pescara,42.46,14.21|Napoli,40.85,14.27
Bari,41.12,16.87|Catanzaro,38.91,16.59|Palermo,38.12,13.36|Catania,37.50,15.09|Cagliari,39.22,9.12
Sassari,40.73,8.56|Bastia,42.70,9.45|Ajaccio,41.93,8.74|Nice,43.70,7.27|Marseille,43.30,5.37
Lyon,45.76,4.84|Grenoble,45.19,5.72|Montpellier,43.61,3.88|Toulouse,43.60,1.44|Bordeaux,44.84,-0.58
Dijon,47.32,5.04|Strasbourg,48.57,7.75|Paris,48.86,2.35|Lille,50.63,3.06|Nantes,47.22,-1.55
Rennes,48.12,-1.68|Genève,46.20,6.14|Lausanne,46.52,6.63|Bern,46.95,7.45|Basel,47.56,7.59
Zürich,47.38,8.54|Lugano,46.00,8.95|Innsbruck,47.27,11.39|Salzburg,47.80,13.04|Wien,48.21,16.37
Graz,47.07,15.44|München,48.14,11.58|Stuttgart,48.78,9.18|Nürnberg,49.45,11.08
Frankfurt,50.11,8.68|Köln,50.94,6.96|Hannover,52.37,9.73|Hamburg,53.55,9.99|Berlin,52.52,13.40
Leipzig,51.34,12.37|Dresden,51.05,13.74|Ljubljana,46.06,14.51|Zagreb,45.81,15.98|Split,43.51,16.44
Sarajevo,43.86,18.41|Beograd,44.79,20.45|Skopje,42.00,21.43|Tirana,41.33,19.82|Podgorica,42.44,19.26
Budapest,47.50,19.04|Bratislava,48.15,17.11|Praha,50.08,14.44|Brno,49.20,16.61|Kraków,50.06,19.94
Warszawa,52.23,21.01|Gdańsk,54.35,18.65|Wrocław,51.11,17.03|Poznań,52.41,16.93|Vilnius,54.69,25.28
Riga,56.95,24.11|Tallinn,59.44,24.75|Helsinki,60.17,24.94|Tampere,61.50,23.76|Oulu,65.01,25.47
Stockholm,59.33,18.07|Göteborg,57.71,11.97|Malmö,55.60,13.00|Oslo,59.91,10.75|Bergen,60.39,5.32
Trondheim,63.43,10.40|København,55.68,12.57|Aarhus,56.16,10.20|Amsterdam,52.37,4.90
Rotterdam,51.92,4.48|Bruxelles,50.85,4.35|Antwerpen,51.22,4.40|Luxembourg,49.61,6.13
London,51.51,-0.13|Birmingham,52.48,-1.90|Manchester,53.48,-2.24|Edinburgh,55.95,-3.19
Cardiff,51.48,-3.18|Belfast,54.60,-5.93|Dublin,53.35,-6.26|Cork,51.90,-8.47|Reykjavík,64.15,-21.94
Madrid,40.42,-3.70|Barcelona,41.39,2.17|Valencia,39.47,-0.38|Sevilla,37.39,-5.98|Bilbao,43.26,-2.93
Zaragoza,41.65,-0.89|Málaga,36.72,-4.42|Palma,39.57,2.65|Lisboa,38.72,-9.14|Porto,41.15,-8.61
București,44.43,26.10|Cluj-Napoca,46.77,23.60|Constanța,44.18,28.63|Sofia,42.70,23.32
Varna,43.21,27.91|Chișinău,47.01,28.86|Athina,37.98,23.73|Thessaloniki,40.64,22.94
Istanbul,41.01,28.98|Ankara,39.93,32.86|İzmir,38.42,27.14|Nicosia,35.19,33.38|Valletta,35.90,14.51
Kyiv,50.45,30.52|Lviv,49.84,24.03|Odesa,46.48,30.72|Kharkiv,49.99,36.23|Dnipro,48.46,35.05
Minsk,53.90,27.57|Kaliningrad,54.71,20.51|Moskva,55.76,37.62|Sankt-Peterburg,59.93,30.34
""".replace("\n", "|").strip("|").split("|")]
