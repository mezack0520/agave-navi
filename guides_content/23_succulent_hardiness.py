"""多肉・塊根・サボテンほかの耐寒性。表は耐寒リスト(plants_hardiness.json)から組む。表を直すときはスプレッドシートを直し、
scripts/import-hardiness.py で書き出し直す。アガベは 01_agave_winter_hardiness.py。"""
import json
import os

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'plants_hardiness.json'), encoding='utf-8') as _f:
    _D = json.load(_f)

_PLACE = {'屋外余裕': '屋外', '屋外不織布': '不織布', '屋外軒下': '軒下', '室内': '室内'}
_ROOT = {'オトンナ', 'チレコドン', 'ドルステニア', 'アデニア', 'フォッケア', 'ゲラルダンサス', 'クセロシキオス', 'ステファニア', 'ディオスコレア',
         'パキコルムス', 'フォークイエリア', 'ボーカルネア', 'ヤトロファ', 'センナ', 'ペラルゴニウム', 'プレクトランサス', 'アオギリ',
         'コミカンソウ', 'ボウィエア', 'アルブカ', 'レデボウリア'}
_SECTIONS = (
    ('ユーフォルビア', lambda r: r['genus'] == 'ユーフォルビア'),
    ('パキポディウムとアデニウム', lambda r: r['genus'] in ('パキポディウム', 'アデニウム')),
    ('そのほかの塊根植物と球根', lambda r: r['genus'] in _ROOT),
    ('サボテン', lambda r: r['family'] == 'サボテン科'),
    ('アロエとハオルチア', lambda r: r['family'] == 'ツルボラン科'),
    ('サンスベリアとユッカ', lambda r: r['genus'] in ('ドラセナ', 'ユッカ')),
    ('そのほかの多肉植物', lambda r: r['family'] in ('ベンケイソウ科', 'ハマミズナ科')
     or r['genus'] in ('セネシオ', 'フェルニア', 'オルベア', 'セロペギア')),
    ('チランジア・ビカクシダ・ラン', lambda r: r['family'] in ('パイナップル科', 'ウラボシ科', 'ラン科')),
    ('観葉植物と庭木', lambda r: True),
)


# 表の前に置く株の写真
_SHOTS = {'サボテン': '{{photo:glaucum-top|アカントカリキウム グラウカム。冬は軒下に置きます。}}\n'
                     '{{photo:hannya-top|アストロフィツムの白条般若。こちらも冬は軒下です。}}'}


def _deg(c):
    return ('−' if c < 0 else '') + f'{abs(c):g}℃'


def _label(r):
    if r['genus'] == 'ドラセナ' and r['type'] != '通年':
        return 'サンスベリア'
    return r['genus']


def _tables():
    n_genus = {}
    for r in _D['rows']:
        n_genus[r['genus']] = n_genus.get(r['genus'], 0) + len(r['names'])
    left, out, total = list(_D['rows']), [], 0
    for title, hit in _SECTIONS:
        rows = [r for r in left if hit(r)]
        left = [r for r in left if not hit(r)]
        single = len({_label(r) for r in rows}) == 1
        plants = sorted((('' if single else _label(r), r['c'], _PLACE[r['winter']], n, r) for r in rows for n in r['names']
                         if n != r['genus'] or n_genus[r['genus']] == 1),   # 種の分からない株は属の名前で入っている
                        key=lambda x: x[:4])
        body = ['| 品種 | 耐寒温度 | 冬 | 生育型 | 雨 |', '|---|---:|:---:|:---:|:---:|']
        for g, c, place, n, r in plants:
            name = f'**{n}**' if single or g in n else f'{g} **{n}**'
            body.append(f"| {name}{'※' if r['estimated'] else ''} | {_deg(c)} | {place} | {r['type']} | {r['rain']} |")
        total += len(plants)
        shot = _SHOTS[title] + '\n\n' if title in _SHOTS else ''
        out.append(f"## {title}の耐寒温度({len(plants)}種)\n\n" + shot + '\n'.join(body))
    return '\n\n'.join(out), total


_TABLES, _N = _tables()
_cactus = [r for r in _D['rows'] if r['family'] == 'サボテン科']
_n_cactus = sum(len(r['names']) for r in _cactus)
_n_eave = sum(len(r['names']) for r in _cactus if r['winter'] == '屋外軒下')

META = {
    'slug': 'succulent-hardiness',
    'title': '多肉植物・塊根植物・サボテンの耐寒温度一覧: 冬の置き場と生育型',
    'description': f'ユーフォルビア、パキポディウム、サボテン、アロエ、ハオルチア、サンスベリアなど{_N}種の耐寒温度を一覧にしました。'
                   '東京の冬に室内・軒下・屋外のどこへ置くかと、夏型・冬型の生育型もあわせて確かめられます。',
    'keywords': '多肉植物,塊根植物,サボテン,耐寒性,耐寒温度,ユーフォルビア,パキポディウム,アロエ,冬型',
    'category': '多肉植物',
    'read_min': 6,
    'lead': f'東京・練馬で育てている多肉植物、塊根植物、サボテン、観葉植物{_N}種の耐寒温度と、冬の置き場の一覧です。'
            'アガベは別のページにまとめています。',
    'photo': 'glaucum',
    'photo_note': 'アカントカリキウム グラウカム。和名は黒鬼玉で、耐寒温度の目安は−3.9℃です。',
}
RELATED = [
    ('アガベを地植えできる地域と品種', '/guides/agave-outdoor-map.html'),
    ('アガベの耐寒性ガイド', '/guides/agave-winter-hardiness.html'),
    ('塊根植物(コーデックス)入門', '/guides/caudex-intro.html'),
    ('東京近郊での冬越し実体験', '/guides/wintering-tokyo.html'),
]
CONTENT = f"""
## 早見

- **屋外のまま越すもの**: ユッカ(グラウカ −34.4℃、ロストラータ −28.9℃)、センペルビブム(−28.9℃)、団扇サボテン(−9.4℃)、錦珊瑚(−9.4℃)
- **サボテン**は{_n_cactus}種のうち{_n_eave}種が軒下です。水を切って乾かせば、−4℃から−7℃あたりまで耐えます
- **パキポディウム**のグラキリスと恵比寿笑い、**アデニウム**は10℃が目安です。最低気温が10℃を切る前に室内へ入れます
- **ユーフォルビア**は、オベサ(−1.1℃)とホリダ(−3.9℃)が軒下、花キリン・彩雲閣・ミルクブッシュ(4.4℃)は室内です
- **冬型**のオトンナ、チレコドン、亀甲竜は冬に育ちます。室内の日の当たる場所で、水も続けます

## 表の見方

- **耐寒温度**は USDA の耐寒帯の下限です。乾かして育てた成株の目安で、無傷で済む温度ではありません。濡れたまま凍ると、もっと高い温度で傷みます
- **冬**は東京での置き場です。「軒下」は雨の当たらない屋外、「不織布」は寒い夜だけ1枚かける品種です
- **雨**は、〇 強い、△ 注意が要る、× 弱い
- **※** は数値の出典が見つからず、近い種から推定したものです

置き場の夜の温度は、天気予報より低くなることがあります。{{{{aff:最高最低温度計 デジタル 園芸|最高最低温度計}}}}を株の高さに置いて確かめてください。

{_TABLES}

数値の出典: World of Succulents、LLIFLE、San Marcos Growers ほか。置き場と雨は、練馬の気候に合わせて付けています。アガベの167品種は[アガベの耐寒性ガイド](/guides/agave-winter-hardiness.html)にあります。
"""
