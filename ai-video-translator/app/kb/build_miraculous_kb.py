"""Generates miraculous.json — the Miraculous: Tales of Ladybug & Cat Noir knowledge base.

Source names (French original / English / Brazilian Portuguese) are the established names from the
series. Hebrew forms are PROPOSALS (transliterations or translations) marked "unverified": the
Hebrew dub's official names could not be verified from a reliable source when this was built.
The user confirms or picks an alternative in the Dictionary screen, which marks the entry "user".

Entry: id, type, names{fr,en,pt,es}, he[candidates, first = default], status, gender, note, rewrite{lang:[regex, replacement]}
Types: character, hero, kwami, miraculous, power, villain, place, phrase, term
"""
import json, os

E = []


def add(id, type, names, he, gender='', note='', status='unverified', rewrite=None):
    E.append(dict(id=id, type=type, names=names, he=he if isinstance(he, list) else [he],
                  status=status, gender=gender, note=note, rewrite=rewrite or {}))


ALL = lambda *n: dict(fr=list(n), en=list(n), pt=list(n), es=list(n))

# ---------------------------------------------------------------- heroes
add('ladybug', 'hero', dict(fr=['Ladybug'], en=['Ladybug'], pt=['Ladybug'], es=['Ladybug']),
    ['חיפושית', 'ליידיבאג'], 'f',
    'The Hebrew dub translates "Ladybug" into Hebrew (TV Tropes, DubNameChange). User calls the show "החיפושית המופלאה".')
add('cat_noir', 'hero', dict(fr=['Chat Noir'], en=['Cat Noir'], pt=['Cat Noir'], es=['Cat Noir']),
    ['קאט נואר', 'החתול השחור', 'שה נואר'], 'm', 'Used as "קאט נואר" in the translated season-7 episodes.')
add('rena_rouge', 'hero', ALL('Rena Rouge'), ['רנה רוז\'', 'רנה רוג\''], 'f')
add('carapace', 'hero', ALL('Carapace'), ['קרפאס', 'שריון'], 'm')
add('queen_bee', 'hero', dict(fr=['Queen Bee'], en=['Queen Bee'], pt=['Queen Bee', 'Abelha Rainha'], es=['Queen Bee']),
    ['מלכת הדבורים', 'קווין בי'], 'f')
add('viperion', 'hero', ALL('Viperion'), ['ויפריון'], 'm')
add('ryuko', 'hero', ALL('Ryuko'), ['ריוקו'], 'f')
add('pegasus', 'hero', dict(fr=['Pegasus'], en=['Pegasus'], pt=['Pegasus', 'Pégaso'], es=['Pegaso']), ['פגסוס'], 'm')
add('bunnyx', 'hero', ALL('Bunnyx'), ['באניקס'], 'f')
add('multimouse', 'hero', dict(fr=['Multisouris'], en=['Multimouse'], pt=['Multimouse', 'Multirrato'], es=['Multimouse']),
    ['מולטימאוס', 'רב-עכבר'], 'f')
add('king_monkey', 'hero', dict(fr=['Roi Singe'], en=['King Monkey'], pt=['Rei Macaco'], es=['Rey Mono']), ['המלך קוף'], 'm')

# ---------------------------------------------------------------- villains
add('hawk_moth', 'villain', dict(fr=['Papillon', 'Le Papillon'], en=['Hawk Moth', 'Hawkmoth'], pt=['Hawk Moth'], es=['Lepidóptero', 'Hawk Moth']),
    ['הוק מות\'', 'הפרפר'], 'm', 'French original: Le Papillon (the Butterfly).')
add('mayura', 'villain', ALL('Mayura'), ['מאיורה'], 'f')
add('shadow_moth', 'villain', dict(fr=['Papillombre'], en=['Shadow Moth'], pt=['Shadow Moth'], es=['Shadow Moth']), ['שאדו מות\'', 'פרפר הצל'], 'm')
add('monarch', 'villain', dict(fr=['Monarque'], en=['Monarch'], pt=['Monarca'], es=['Monarca']), ['מונרך', 'המונרך'], 'm')
add('chat_blanc', 'villain', ALL('Chat Blanc'), ['החתול הלבן', 'שה בלאן'], 'm')
add('volpina', 'villain', ALL('Volpina'), ['וולפינה'], 'f')
add('lady_wifi', 'villain', ALL('Lady Wifi'), ['ליידי וייפיי'], 'f')
add('stoneheart', 'villain', dict(fr=['Cœur de pierre', 'Coeur de pierre'], en=['Stoneheart'], pt=['Coração de Pedra'], es=['Corazón de Piedra']),
    ['לב האבן'], 'm')

# ---------------------------------------------------------------- characters
for i, (fr, he, g, *alts) in enumerate([
    ('Marinette', 'מרינט', 'f'), ('Dupain-Cheng', 'דופן-צ\'נג', ''), ('Adrien', 'אדריאן', 'm'),
    ('Agreste', 'אגרסט', ''), ('Alya', 'אליה', 'f'), ('Césaire', 'סזר', ''), ('Nino', 'נינו', 'm'),
    ('Chloé', 'קלואי', 'f'), ('Bourgeois', 'בורז\'ואה', ''), ('Gabriel', 'גבריאל', 'm'), ('Nathalie', 'נטלי', 'f'),
    ('Lila', 'לילה', 'f'), ('Luka', 'לוקה', 'm'), ('Kagami', 'קגאמי', 'f'), ('Félix', 'פליקס', 'm'),
    ('Sabine', 'סבין', 'f'), ('Tom', 'טום', 'm'), ('Max', 'מקס', 'm'), ('Kim', 'קים', 'm'), ('Alix', 'אליקס', 'f'),
    ('Rose', 'רוז', 'f'), ('Juleka', 'ג\'ולקה', 'f'), ('Mylène', 'מילן', 'f'), ('Ivan', 'איוון', 'm'),
    ('Nathaniel', 'נתנאל', 'm'), ('Sabrina', 'סברינה', 'f'), ('Zoé', 'זואי', 'f'), ('Marc', 'מארק', 'm'),
    ('Manon', 'מנון', 'f'), ('Nadja', 'נדיה', 'f'), ('Jagged Stone', 'ג\'אגד סטון', 'm'),
    ('Bustier', 'בוסטייה', 'f'), ('Damoclès', 'דמוקלס', 'm'), ('Wang Fu', 'וואנג פו', 'm'), ('Marianne', 'מריאן', 'f'),
    ('Su-Han', 'סו-האן', 'm'), ('Amélie', 'אמלי', 'f'), ('Émilie', 'אמילי', 'f'), ('Gorizilla', 'גוריזילה', 'm'),
]):
    names = dict(fr=[fr], en=[fr.replace('é', 'e').replace('è', 'e')] if 'é' in fr or 'è' in fr else [fr], pt=[fr], es=[fr])
    if fr == 'Zoé':
        names['en'] = ['Zoe']
    add('c_' + fr.lower().replace(' ', '_').replace('é', 'e').replace('è', 'e').replace('-', '_'), 'character', names, he, g)
add('master_fu', 'character', dict(fr=['Maître Fu'], en=['Master Fu'], pt=['Mestre Fu'], es=['Maestro Fu']),
    ['המאסטר פו', 'מאסטר פו'], 'm')

# ---------------------------------------------------------------- kwamis
for name, he, g in [('Tikki', 'טיקי', 'f'), ('Plagg', 'פלאג', 'm'), ('Wayzz', 'וייז', 'm'), ('Trixx', 'טריקס', ''),
                    ('Pollen', 'פולן', 'f'), ('Nooroo', 'נורו', 'm'), ('Duusu', 'דוסו', ''), ('Sass', 'סאס', 'm'),
                    ('Longg', 'לונג', 'm'), ('Kaalki', 'קאלקי', 'f'), ('Fluff', 'פלאף', ''), ('Mullo', 'מולו', ''),
                    ('Xuppu', 'שופו', 'm'), ('Roaar', 'רואר', ''), ('Ziggy', 'זיגי', ''), ('Barkk', 'בארק', ''),
                    ('Stompp', 'סטומפ', ''), ('Daizzi', 'דייזי', ''), ('Orikko', 'אוריקו', '')]:
    add('k_' + name.lower(), 'kwami', ALL(name), he, g)

# ---------------------------------------------------------------- miraculous objects & terms
add('miraculous', 'term', dict(fr=['Miraculous'], en=['Miraculous', 'Miraculouses'], pt=['Miraculous'], es=['Miraculous']),
    ['מירקולוס', 'מופלא'], '', 'Magic jewels that give powers.')
add('kwami', 'term', dict(fr=['kwami', 'kwamis'], en=['kwami', 'kwamis'], pt=['kwami', 'kwamis'], es=['kwami', 'kwamis']), ['קוואמי'])
add('akuma', 'term', dict(fr=['akuma', 'akumas'], en=['akuma', 'akumas'], pt=['akuma', 'akumas'], es=['akuma', 'akumas']), ['אקומה'])
add('amok', 'term', ALL('amok', 'amoks'), ['אמוק'])
add('sentimonster', 'term', dict(fr=['sentimonstre', 'sentimonstres'], en=['sentimonster', 'sentimonsters'],
                                 pt=['sentimonstro', 'sentimonstros'], es=['sentimonstruo', 'sentimonstruos']), ['סנטימפלץ', 'סנטימונסטר'])
add('guardian', 'term', dict(fr=['Gardien', 'Gardienne'], en=['Guardian'], pt=['Guardião', 'Guardiã'], es=['Guardián', 'Guardiana']), ['השומר', 'השומרת'])
add('miracle_box', 'term', dict(fr=['Boîte à Miraculous', 'Miracle Box'], en=['Miracle Box'], pt=['Caixa dos Miraculous', 'Miracle Box'],
                                es=['Caja de los Miraculous']), ['תיבת המירקולוס'])
add('akumatize', 'term', dict(fr=['akumatisé', 'akumatisée', 'akumatiser'], en=['akumatized', 'akumatize'],
                              pt=['akumatizado', 'akumatizada', 'akumatizou', 'akumatizar'], es=['akumatizado', 'akumatizada']),
    ['הפך לנבל', 'עבר אקומה'], '', 'Verb: replaced by its meaning before machine translation so the grammar stays correct.',
    rewrite={'fr': [[r"\ba akumatisé\b", 'a transformé en super-vilain'], [r"\bakumatisée?s?\b", 'transformé en super-vilain']],
             'pt': [[r"\bakumatizou\b", 'transformou em supervilão'], [r"\bakumatizad[oa]s?\b", 'transformado em supervilão'],
                    [r"\bakumatizar\b", 'transformar em supervilão']],
             'en': [[r"\bakumatized\b", 'turned into a supervillain'], [r"\bakumatize\b", 'turn into a supervillain']],
             'es': [[r"\bakumatizad[oa]s?\b", 'convertido en supervillano']]})

# ---------------------------------------------------------------- powers
add('lucky_charm', 'power', ALL('Lucky Charm'), ['קסם המזל', 'לאקי צ\'ארם'], '', 'Ladybug\'s creation power.')
add('miraculous_ladybug', 'power', ALL('Miraculous Ladybug'), ['חיפושית מופלאה!', 'מירקולוס ליידיבאג!'], '', 'The magic fix-everything spell at the end of each fight.')
add('cataclysm', 'power', dict(fr=['Cataclysme'], en=['Cataclysm'], pt=['Cataclismo'], es=['Cataclismo']), ['הרס כולל', 'קטקליזם'])
add('mirage', 'power', dict(fr=['Mirage'], en=['Mirage'], pt=['Miragem'], es=['Espejismo']), ['מירז\'', 'אשליה'])
add('shellter', 'power', dict(fr=['Protection'], en=['Shell-ter', 'Shellter'], pt=['Proteção'], es=['Protección']), ['מגן'])
add('venom', 'power', dict(fr=['Venin'], en=['Venom'], pt=['Veneno'], es=['Veneno']), ['עוקץ', 'ארס'])
add('second_chance', 'power', dict(fr=['Seconde chance'], en=['Second Chance'], pt=['Segunda Chance'], es=['Segunda Oportunidad']), ['הזדמנות שנייה'])
add('burrow', 'power', dict(fr=['Terrier'], en=['Burrow'], pt=['Toca'], es=['Madriguera']), ['מחילה'])
add('multitude', 'power', ALL('Multitude'), ['ריבוי', 'מולטיטוד'])
add('voyage', 'power', dict(fr=['Voyage'], en=['Voyage'], pt=['Viagem'], es=['Viaje']), ['מסע'])

# ---------------------------------------------------------------- catchphrases
add('spots_on', 'phrase', dict(fr=['Tikki, transforme-moi'], en=['Tikki, spots on'], pt=['Tikki, transformar'], es=['Tikki, motas'],),
    ['טיקי, תהפכי אותי!', 'טיקי, נקודות!'], '', 'Marinette transforms.')
add('claws_out', 'phrase', dict(fr=['Plagg, transforme-moi'], en=['Plagg, claws out'], pt=['Plagg, transformar'], es=['Plagg, garras fuera']),
    ['פלאג, תהפוך אותי!', 'פלאג, טפרים בחוץ!'], '', 'Adrien transforms.')
add('spots_off', 'phrase', dict(fr=['Détransforme-moi'], en=['Spots off'], pt=['Destransformar'], es=['Motas fuera']), ['תחזירי אותי!'])
add('claws_in', 'phrase', dict(fr=['Détransforme-moi'], en=['Claws in'], pt=['Destransformar'], es=['Garras dentro']), ['תחזיר אותי!'])
add('pound_it', 'phrase', dict(fr=['Bien joué'], en=['Pound it'], pt=['Mandou bem'], es=['Bien hecho']), ['כל הכבוד!', 'תן כיף!'],
    '', 'Fist-bump catchphrase after a win. PT form unverified.')
add('bye_butterfly', 'phrase', dict(fr=['Au revoir, petit papillon'], en=['Bye bye, little butterfly'], pt=['Tchau, tchau, borboletinha'],
                                    es=['Adiós, pequeña mariposa']), ['להתראות, פרפר קטן'], '', 'PT form unverified.')
add('no_more_evil', 'phrase', dict(fr=['Libère-toi du mal, petit Akuma'], en=['No more evil-doing for you, little akuma'],
                                   pt=['Chega de maldade, pequeno akuma'], es=['Se acabó el mal, pequeño akuma']), ['די לרוע, אקומה קטן!'], '', 'PT/ES forms unverified.')
add('fly_akuma', 'phrase', dict(fr=['Envole-toi, petit akuma'], en=['Fly away, my little akuma'], pt=['Voe, meu pequeno akuma', 'Voa, meu pequeno akuma'],
                                es=['Vuela, mi pequeño akuma']), ['עוף, אקומה קטן שלי'])

# ---------------------------------------------------------------- places
add('paris', 'place', dict(fr=['Paris'], en=['Paris'], pt=['Paris'], es=['París']), ['פריז'], '', '', 'verified')
add('eiffel', 'place', dict(fr=['Tour Eiffel'], en=['Eiffel Tower'], pt=['Torre Eiffel'], es=['Torre Eiffel']), ['מגדל אייפל'], '', '', 'verified')
add('school', 'place', dict(fr=['Collège Françoise Dupont'], en=['Françoise Dupont High School', 'Collège Françoise Dupont'],
                           pt=['Colégio Françoise Dupont'], es=['Colegio Françoise Dupont']), ['תיכון פרנסואז דופון'])
add('grand_paris', 'place', dict(fr=['Grand Paris'], en=['Le Grand Paris'], pt=['Grand Paris'], es=['Grand Paris']), ['מלון גרנד פריז'])
add('liberty', 'place', ALL('Liberty'), ['הליברטי'], '', 'Luka and Juleka\'s houseboat.')

# ---------------------------------------------------------------- season 7 (chosen while translating "Camilo", S7E7)
# Hebrew forms below are the ones used in that episode's reviewed subtitles, kept so later episodes match.
# They are translations, not confirmed official Hebrew-dub names.
add('c_camilo', 'character', dict(fr=['Camilo Pista', 'Camilo'], en=['Camilo Pista', 'Camilo'], pt=['Camilo Pista', 'Camilo', 'Camelo Pista'],
                                  es=['Camilo Pista', 'Camilo']), ['קמילו פיסטה', 'קמילו'], 'm', "Nathalie's adoptive father, member of the Kingdom.")
add('c_tomoe', 'character', dict(fr=['Tsurugi'], en=['Tsurugi'], pt=['Tsurugi', 'Tissurugi'], es=['Tsurugi']), ['צורוגי'], 'f')
add('c_andre', 'character', dict(fr=['André Glacier', 'André le glacier'], en=['André Glacier', 'André the Ice Cream Man'],
                                 pt=['André Sorveteiro'], es=['André Heladero']), ['אנדרה מוכר הגלידה'], 'm')
add('chrysalis', 'villain', dict(fr=['Chrysalide'], en=['Chrysalis'], pt=['Crisálida', 'Crisales'], es=['Crisálida']), ['כריסליס'], 'f')
add('weredad', 'villain', dict(fr=['Loup-Papa'], en=['Weredad'], pt=['Lobo Pai'], es=['Lobo Papá']), ['אבא זאב'], 'm', "Tom's akumatized form.")
add('qilin', 'villain', dict(fr=['Qilin'], en=['Qilin'], pt=['Qilin', 'Chilin'], es=['Qilin']), ["צ'ילין"], 'f', "Sabine's akumatized form.")
add('absolute_dad', 'villain', dict(fr=['Papa Absolu'], en=['Absolute Dad'], pt=['Papai Absoluto'], es=['Papá Absoluto']), ['האבא המוחלט', 'אבא מוחלט'], 'm')
add('bogeyman', 'villain', dict(fr=['Croque-mitaine'], en=['Bogeyman'], pt=['Bicho Papão'], es=['Coco']), ['הבובו'], 'm')
add('kingdom', 'term', dict(fr=['le Royaume'], en=['the Kingdom'], pt=['o reino', 'reino'], es=['el reino']), ['הממלכה'], '', 'Secret society after the Miraculous.')
add('sumikaisu', 'term', dict(fr=['Sumikaisu'], en=['Sumikaisu'], pt=['Sumikaisu', 'Sumecaiço'], es=['Sumikaisu']), ['סומיקאיסו'], '', 'Magical memory tattoo.')
add('ultra_akuma', 'term', dict(fr=['Ultrakuma'], en=['Ultrakuma'], pt=['Ultracuma', 'Ultrakuma'], es=['Ultrakuma']), ['אולטרה-אקומה'])
add('magic_charm', 'term', dict(fr=['talismans magiques'], en=['magic charms'], pt=['talismãs mágicos', 'talismã mágico'], es=['talismanes mágicos']),
    ['הקמעות הקסומים', 'קמע קסום'])
add('miraculars', 'term', dict(fr=['Miraculeurs'], en=['Miraculers'], pt=['Miraculars', 'Miraculares'], es=['Miraculers']), ['המופלאים'])
add('de_evilize', 'phrase', dict(fr=['Il est temps de désévilliser'], en=['Time to de-evilize'], pt=['Hora de aniquilar a maldade'],
                                 es=['Es hora de desmalignizar']), ['הגיע הזמן לסלק את הרוע!'])
add('dark_wings_fall', 'phrase', dict(fr=['Ailes sombres, tombez'], en=['Dark wings, fall'], pt=['Asas negras caem', 'Asas negras, caiam'],
                                      es=['Alas oscuras, caed']), ['כנפיים אפלות, היעלמו!'])
add('detransform', 'phrase', dict(fr=['Détransformation'], en=['Detransformation'], pt=['Metamorfose reversa'], es=['Destransformación']), ['ביטול שינוי!'])
add('double_transform', 'phrase', dict(fr=['double transformation'], en=['double transformation'], pt=['metamorfose dupla'], es=['doble transformación']),
    ['שינוי כפול!'])

# ---------------------------------------------------------------- official Hebrew dub names (Disney+ Israel, 2022)
# Source: Hebrew Wikipedia, "המופלאה: הרפתקאות ליידי באג – דמויות" and the series article (cast table with Hebrew
# voice actors), read 2026-12-05. These override the earlier guesses and are marked verified.
OFFICIAL = {
    'ladybug': ['חיפושית', 'החיפושית', 'ליידי באג'], 'cat_noir': ['חתול שחור', 'החתול השחור'],
    'hawk_moth': ['עש לילה'], 'monarch': ['מונרך'], 'chrysalis': ['כריסאליס'], 'mayura': ['מאיורה'],
    'rena_rouge': ["רינה רוז'"], 'viperion': ['ויפריון'], 'ryuko': ['ריוקו'], 'queen_bee': ['מלכת הדבורים'],
    'pegasus': ['פגסוס'], 'bunnyx': ['באניקס'], 'weredad': ['אב זאב'], 'qilin': ["צ'ילין"],
    'miraculous': ['מופלא', 'המופלאים', 'מירקולוס'], 'kwami': ['קוואמי', 'קוואמים'], 'akuma': ['אקומה', 'אקומות'],
    'c_tomoe': ['טסורוגי', 'טומואה טסורוגי'],
    'k_tikki': ['טיקי'], 'k_plagg': ['פלאג'], 'k_trixx': ['טריקס'], 'k_wayzz': ['ווייז'], 'k_pollen': ['פולן'],
    'k_nooroo': ['נורו'], 'k_duusu': ['דוסו'], 'k_longg': ['לונג'], 'k_sass': ['סאס'], 'k_xuppu': ["ז'ופו"],
    'k_mullo': ['מולו'], 'k_kaalki': ['קאלקי'], 'k_daizzi': ['דייזי'], 'k_fluff': ['פלאף'], 'k_roaar': ['רואר'],
    'k_barkk': ['בארק'], 'k_orikko': ['אוריקו'], 'k_ziggy': ['זיגי'], 'k_stompp': ['סטומפ'],
}
for e in E:
    if e['id'] in OFFICIAL:
        e['he'] = OFFICIAL[e['id']] + [h for h in e['he'] if h not in OFFICIAL[e['id']]]
        e['status'] = 'verified'
        e['note'] = (e.get('note', '') + ' Official Hebrew dub name (he.wikipedia).').strip()

json.dump(dict(name='Miraculous: Tales of Ladybug & Cat Noir', version=1, entries=E),
          open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'miraculous.json'), 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1)
print(len(E), 'entries')
