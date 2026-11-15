# Библиографический указатель (`media-market-abm`)

Указатель объединяет рецензируемые публикации, монографии и институциональные источники, на которые опираются численные параметры, эконометрические оценки и структурные правила агент-ориентированной модели кинорынка США. Машиночитаемые привязки параметров хранятся в [`data/reference/literature_params.json`](../data/reference/literature_params.json) и [`data/reference/model_assumptions.json`](../data/reference/model_assumptions.json). При переносе теоретических и эконометрических конструкций из смежных отраслей явно указана исходная предметная область исследования.

---

## 1. Источники параметров и институциональных правил модели производства (`v1`)

1. **Vogel, H. L. (2020)** (`vogel2020`). *Entertainment Industry Economics: A Guide for Financial Analysis*, 10th ed. Cambridge University Press. https://doi.org/10.1017/9781108675499
   - Опора в `v1`: длительности препродакшна, съемок и постпродакшна до мастер-копии (pp. 102, 179, 235), доля проката `rental_share` (табл. 3.3), структура поступлений по окнам кинотеатров, видео и ТВ с лагом платного ТВ `pay_tv_lag_weeks = 52` нед. (табл. 3.6, pp. 182, 209), средний отраслевой бюджет `b_ref` и норматив `P&A` (табл. 4.2).
2. **Eliashberg, J., Elberse, A., & Leenders, M. A. A. M. (2006)** (`eel2006`). The Motion Picture Industry: Critical Issues in Practice, Current Research, and New Research Directions. *Marketing Science*, 25(6), 638-661. https://doi.org/10.1287/mksc.1050.0177
   - Опора в `v1`: декомпозиция конвейера киностудии на стадии отбора сценария (greenlight), препродакшна, съемок, постпродакшна и релиза (p. 641) и управление портфельным риском.
3. **Bertolotti, F., & Roman, S. (2022)** (`br2022`). Risk Sensitive Scheduling Strategies of Production Studios on the US Movie Market: An Agent-based Simulation. *Intelligenza Artificiale*, 16(1), 81-92. https://doi.org/10.3233/IA-210123 (код и данные: https://doi.org/10.5281/zenodo.6027233)
   - Опора в `v1`: пуассоновский поток сценариев, стохастический множитель съемочного периода `U(0.5, 1.5)`, нижняя граница окна подготовки релиза (`12` нед.) и календарный выбор недели премьеры с индивидуальной чувствительностью студий к конкуренции `r_s`.
4. **Einav, L. (2007)** (`einav2007`). Seasonality in the U.S. Motion Picture Industry. *The RAND Journal of Economics*, 38(1), 127-145. https://doi.org/10.1111/j.1756-2171.2007.tb00048.x
   - Опора в `v1`: недельный сезонный индекс емкости кинорынка США и годовой горизонт выбора даты премьеры от готовой мастер-копии (`[12, 52]` нед.).
5. **Waterman, D., & Weiss, A. A. (2010)** (`ww2010`). Time Consistency and Seller Commitment in Intertemporal Movie Distribution: An Empirical Study of the Video Window. *The Journal of Industrial Economics*, 58(3), 717-746. https://doi.org/10.1111/j.1467-6451.2010.00441.x
   - Опора в `v1`: эмпирический лаг выхода фильма на рынок домашних видеоносителей (`video_lag_weeks = 26` нед. после кинотеатральной премьеры на выборке свыше 1 150 фильмов США 1988-1997 гг.).
6. **Lehmann, D. R., & Weinberg, C. B. (2000)** (`lw2000`). Sales Through Sequential Distribution Channels: An Application to Movies and Videos. *Journal of Marketing*, 64(3), 18-33. https://doi.org/10.1509/jmkg.64.3.18.18026
   - Опора в `v1`: последовательная межвременная монетизация релиза между первичным кинотеатральным прокатом и вторичным окном домашнего видео.
7. **De Vany, A., & Walls, W. D. (1996)** (`dvw1996`). Bose-Einstein Dynamics and Adaptive Contracting in the Motion Picture Industry. *The Economic Journal*, 106(439), 1493-1514. https://doi.org/10.2307/2235197
   - Опора в `v1`: контрактный минимум показа в кинотеатрах (`min_run_weeks = 4` нед., p. 1502) и контрольные ориентиры неравенства кассовых сборов для внешней валидации.
8. **De Vany, A., & Walls, W. D. (1997)** (`dvw1997`). The Market for Motion Pictures: Rank, Revenue, and Survival. *Economic Inquiry*, 35(4), 783-797. https://doi.org/10.1111/j.1465-7295.1997.tb01964.x
   - Опора в `v1`: характеристики выживаемости релизов на экранах и растущего риска снятия с проката для сверки прокатной динамики.
9. **De Vany, A., & Walls, W. D. (1999)** (`dvw1999`). Uncertainty in the Movie Industry: Does Star Power Reduce the Terror of the Box Office? *Journal of Cultural Economics*, 23(4), 285-318. https://doi.org/10.1023/A:1007608125988
   - Опора в `v1`: разделение вклада звезд и бюджета при тяжелом хвосте неопределенности, масштабно-нейтральный скрининг проектов и реперные отношения `gross / budget` по возрастным рейтингам MPAA (табл. 4).
10. **Ravid, S. A. (1999)**. Information, Blockbusters, and Stars: A Study of the Film Industry. *The Journal of Business*, 72(4), 463-492. https://doi.org/10.1086/209624
    - Опора в `v1`: раздельное влияние кассовой истории и критической репутации команды на сборы и оценки качества, масштабно-нейтральный отбор на опорном бюджете `b_ref` и экономическая роль рейтингов MPAA.
11. **Elberse, A., & Eliashberg, J. (2003)** (`ee2003`). Demand and Supply Dynamics for Sequentially Released Products in International Markets: The Case of Motion Pictures. *Marketing Science*, 22(3), 329-354. https://doi.org/10.1287/mksc.22.3.329.17740
    - Опора в `v1`: разграничение прямого и опосредованного через ширину проката вклада маркетинга и звездного состава в кассовые сборы (p. 346).
12. **Weinstein, M. (1998)** (`weinstein1998`). Profit-Sharing Contracts in Hollywood: Evolution and Analysis. *The Journal of Legal Studies*, 27(1), 67-112. https://doi.org/10.1086/468014
    - Опора в `v1`: институциональный режим попроектной контрактации свободных агентов после распада студийной системы долгосрочных контрактов (`talent_returns_to_pool_on_bankruptcy = true`).
13. **Miller, D., & Shamsie, J. (1996)** (`ms1996`). The Resource-Based View of the Firm in Two Environments: The Hollywood Film Studios from 1936 to 1965. *Academy of Management Journal*, 39(3), 519-543. https://doi.org/10.2307/256654
    - Опора в `v1`: переход голливудских студий от закрепленного штата к гибкой попроектной сборке команд из открытого отраслевого пула талантов.
14. **Storper, M., & Christopherson, S. (1987)** (`sc1987`). Flexible Specialization and Regional Industrial Agglomerations: The Case of the U.S. Motion Picture Industry. *Annals of the Association of American Geographers*, 77(1), 104-117. https://doi.org/10.1111/j.1467-8306.1987.tb00147.x
    - Опора в `v1`: вертикальная дезинтеграция кинопроизводства США и свободная межстудийная мобильность режиссеров, сценаристов и актеров между проектами.
15. **Sutton, J. (1989)**. Endogenous Sunk Costs and the Structure of Advertising Intensive Industries. *European Economic Review*, 33(2), 335-344. https://doi.org/10.1016/0014-2921(89)90111-6
    - Опора в `v1`: теоретическое объяснение дуальной структуры рынка из олигопольного ядра `7` студий-мейджоров и конкурентной бахромы независимых релизов `non_majors` (исходно построено для рекламоемких потребительских отраслей).
16. **Clauset, A., Shalizi, C. R., & Newman, M. E. J. (2009)** (`csn2009`). Power-Law Distributions in Empirical Data. *SIAM Review*, 51(4), 661-703. https://doi.org/10.1137/070710111
    - Опора в `v1`: статистическая оценка степенного показателя верхнего хвоста распределения рыночных долей `tail_alpha` с выбором порога усечения по минимуму статистики Колмогорова-Смирнова.
17. **Motion Picture Association (1984)** (`mpa_pg13`). History of the Film Rating System (введение возрастной категории `PG-13` с 1 июля 1984 г.; первый релиз - *Red Dawn*, 10 августа 1984 г.). https://www.filmratings.com/History
    - Опора в `v1`: датировка институционального переключения шкалы возрастных рейтингов `pre_pg13 -> post_pg13` (`1984-07-01`) для проверки структурной перестройки студийных портфелей.
18. **Financial Accounting Standards Board (1981)** (`fasb53`). Statement of Financial Accounting Standards No. 53: Financial Reporting by Producers and Distributors of Motion Picture Films. FASB. https://www.fasb.org
    - Опора в `v1`: нормативный стандарт признания выручки студий по вторичным окнам (аккумуляция около 90% совокупной выручки фильма к 52 неделям от премьеры).
19. **Dixit, A. K., & Pindyck, R. S. (1994)**. *Investment under Uncertainty*. Princeton University Press. https://doi.org/10.1515/9781400830176
    - Опора в `v1`: концепция реальных опционов при необратимых издержках производства (успешный коммерческий релиз открывает студии опцион на запуск сиквелов и франшиз; исходная область - корпоративные инвестиционные решения).

---

## 2. Литературная база следующего этапа (`v2`): динамика мнений, информационные каскады и дискретный выбор зрителей

1. **Deffuant, G., Neau, D., Amblard, F., & Weisbuch, G. (2000)**. Mixing Beliefs Among Interacting Agents. *Advances in Complex Systems*, 3(1-4), 87-98. https://doi.org/10.1142/S0219525900000078
   - Роль в `v2`: парный обмен непрерывными и векторными оценками зрителей с порогом ограниченного доверия на социальном графе.
2. **Hegselmann, R., & Krause, U. (2002)**. Opinion Dynamics and Bounded Confidence Models, Analysis and Exploration. *Journal of Artificial Societies and Social Simulation*, 5(3), 2. https://www.jasss.org/5/3/2.html
   - Роль в `v2`: групповое усреднение мнений соседей внутри доверительного интервала и моделирование фазовых переходов между консенсусом, поляризацией и фрагментацией аудитории.
3. **Watts, D. J., & Strogatz, S. H. (1998)**. Collective Dynamics of 'Small-World' Networks. *Nature*, 393(6684), 440-442. https://doi.org/10.1038/30918
   - Роль в `v2`: топология сети "малого мира" с высокой локальной кластеризацией и короткими путями диффузии зрительских рекомендаций.
4. **Barabasi, A.-L., & Albert, R. (1999)**. Emergence of Scaling in Random Networks. *Science*, 286(5439), 509-512. https://doi.org/10.1126/science.286.5439.509
   - Роль в `v2`: механизм предпочтительного присоединения и формирование безмасштабных сетей с узлами-лидерами мнений (критики и медийные каналы).
5. **Welch, I. (1992)**. Sequential Sales, Learning, and Cascades. *The Journal of Finance*, 47(2), 695-732. https://doi.org/10.1111/j.1540-6261.1992.tb04406.x
   - Роль в `v2`: теоретическая модель последовательных информационных каскадов при фиксированной цене билета (разработана на рынке первичных размещений акций с прямым переносом выводов автора на кассовые чарты кинопроката).
6. **Moretti, E. (2011)**. Social Learning and Peer Effects in Consumption: Evidence from Movie Sales. *The Review of Economic Studies*, 78(1), 356-393. https://doi.org/10.1093/restud/rdq014
   - Роль в `v2`: байесовское обновление ожиданий зрителей на кинорынке США по неожиданным отклонениям сборов стартового уикенда от априорного прогноза и оценка социального мультипликатора сарафанного радио.
7. **Chevalier, J. A., & Mayzlin, D. (2006)**. The Effect of Word of Mouth on Sales: Online Book Reviews. *Journal of Marketing Research*, 43(3), 345-354. https://doi.org/10.1509/jmkr.43.3.345
   - Роль в `v2`: параметризация негативной асимметрии пользовательского сарафанного радио (эмпирически оценена на данных онлайн-продаж книг).
8. **Luca, M. (2015)**. User-Generated Content and Social Media. *Handbook of Media Economics*, Vol. 1B, Ch. 12, pp. 563-592. Elsevier. https://doi.org/10.1016/B978-0-444-63685-0.00012-7
   - Роль в `v2`: учет агрегированных пользовательских и критических рейтингов и двухшагового самоотбора зрителей в просмотр и оставление отзыва.
9. **Mayzlin, D., Dover, Y., & Chevalier, J. (2014)**. Promotional Reviews: An Empirical Investigation of Online Review Manipulation. *American Economic Review*, 104(8), 2421-2455. https://doi.org/10.1257/aer.104.8.2421
   - Роль в `v2`: теоретико-игровые репутационные ограничения на искажение промо-сигналов крупными и малыми игроками (исходно оценено на рынке гостиничных онлайн-платформ).
10. **Kahneman, D., & Tversky, A. (1979)**. Prospect Theory: An Analysis of Decision under Risk. *Econometrica*, 47(2), 263-291. https://doi.org/10.2307/1914185
    - Роль в `v2`: неприятие потерь относительно референтной точки дорелизных ожиданий как микрооснова более резкого спада посещаемости при разочаровании аудитории (исходная область - выбор между рисковыми лотереями).
11. **Berry, S. T. (1994)**. Estimating Discrete-Choice Models of Product Differentiation. *The RAND Journal of Economics*, 25(2), 242-262. https://doi.org/10.2307/2555829
    - Роль в `v2`: структурная модель дискретного выбора зрителем фильма из текущего репертуара недели с внешней альтернативой отказа от похода в кино (`outside good`).
12. **Delre, S. A., Panico, C., & Wierenga, B. (2017)**. Competitive Strategies in the Motion Picture Industry: An ABM to Study Investment Decisions. *International Journal of Research in Marketing*, 34(1), 69-99. https://doi.org/10.1016/j.ijresmar.2016.05.005
    - Роль в `v2`: сценарные режимы эндогенного выбора студиями рыночного позиционирования (массовый или нишевый профиль) и рекламной поддержки с обратной связью от гетерогенной аудитории.
13. **Steiner, P. O. (1952)**. Program Patterns and Preferences, and the Workability of Competition in Radio Broadcasting. *The Quarterly Journal of Economics*, 66(2), 194-223. https://doi.org/10.2307/1882942
    - Роль в `v2`: модель дублирования массовых жанров конкурирующими вещателями при единых ценах за счет игнорирования нишевых предпочтений (исходная область - радиовещание).
14. **Anderson, S. P., & Waldfogel, J. (2015)**. Preference Externalities in Media Markets. *Handbook of Media Economics*, Vol. 1A, Ch. 1, pp. 3-40. Elsevier. https://doi.org/10.1016/B978-0-444-62721-6.00001-9
    - Роль в `v2`: теория экстерналий предпочтений на медиарынках, региональные и демографические различия вкусов и вынужденное согласие меньшинства на компромиссный выбор (`making do`).
15. **Berry, S. T., & Waldfogel, J. (1999)**. Free Entry and Social Inefficiency in Radio Broadcasting. *The RAND Journal of Economics*, 30(3), 397-420. https://doi.org/10.2307/2556055
    - Роль в `v2`: эмпирический анализ неэффективности свободного входа и избыточного дублирования продуктов в дифференцированных медиаотраслях (исходная область - радиовещание).
16. **Berry, S. T., & Waldfogel, J. (2015)**. Empirical Models of Media Markets. *Handbook of Media Economics*, Vol. 1A, Ch. 2, pp. 43-85. Elsevier. https://doi.org/10.1016/B978-0-444-62721-6.00002-0
    - Роль в `v2`: структурное оценивание дискретного выбора потребителей, эндогенного качества и рыночного равновесия на рынках дифференцированного медиапродукта.
17. **De Vany, A., & Lee, C. (2001)**. Quality Signals in Information Cascades and the Dynamics of the Box Office. *The American Economic Review*, 91(2), 325-329. https://doi.org/10.1257/aer.91.2.325
    - Роль в `v2`: разграничение объективных сигналов качества картин и стохастических информационных каскадов зрителей в первые недели кинопроката.
18. **Sawhney, M. S., & Eliashberg, J. (1996)**. A Parsimonious Model for Forecasting Gross Box-Office Revenues of Motion Pictures. *Marketing Science*, 15(2), 113-131. https://doi.org/10.1287/mksc.15.2.113
    - Роль в `v2`: двухстадийная модель динамики бокс-офиса (разделение времени принятия решения зрителем и времени фактического похода в кинозал).
19. **Delre, S. A., Broekhuizen, T. L. J., & Jager, W. (2008)**. Speeding Up Adoption of Products by Deploying Social Networks: An Agent-Based Approach. *Journal of Product Innovation Management*, 25(6), 564-577. https://doi.org/10.1111/j.1540-5885.2008.00322.x
    - Роль в `v2`: агент-ориентированное моделирование влияния сетевой структуры и ранней рекламы на скорость распространения сарафанного радио (исходная область - инновационные продукты).
20. **Broekhuizen, T. L. J., Delre, S. A., & Torres, A. (2011)**. Simulating the Joint Effects of Advertising and Word of Mouth on New Product Diffusion: An Application to the Movie Industry. *International Journal of Research in Marketing*, 28(2), 102-113. https://doi.org/10.1016/j.ijresmar.2010.11.003
    - Роль в `v2`: имитационное моделирование совместного эффекта рекламной экспозиции и сарафанного радио на диффузию кинокартин в кинопрокате.
