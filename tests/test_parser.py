from pricebond.draw_parser import normalize_bond, parse_draw
from pricebond.excel_io import denomination_from_name, read_workbook, sample_workbook
from pricebond.scraper import _parse_link_date

MODERN = """
              DRAW RESULT OF RS.200/- DENOMINATION NATIONAL PRIZE BONDS - 108TH DRAW
					DATED 15-12-2026
                                      First Prize of Rs.750,000/-
                                                408692
                               Second Prize of Rs.250,000/- (05 Prizes)
				 184071	507394	549957	597624	613715
					(2394 Prizes of Rs.1250/- Each)
PART - II								          Page No.1
000666	024639	049987	068619
000802	024910	050510	xxxxxx
"""

PREMIUM = """
       DRAW RESULT OF RS. 40,000/- DENOMINATION PREMIUM PRIZE BONDS (REGISTERED) 39TH DRAW
                                  First Prize of Rs.80,000,000/-
                                                835661
                                Second Prize of Rs.30,000,000/- each (03 Prizes)
                                        005059 205066 733425
PART - II										Page No.1
000098	082425	175639
"""

INLINE = """
         First  Prize of Rs. 700,000/-                  466105
         Second Prize of Rs. 200,000/- (each)  		257675, 395796, 788581   (03 Prizes)
(1199 Prizes of Rs.1,000/- each)
539463	587808	625435
"""

COLON = """
 1st Prize: Rs. 750,000/-
 01 Prize: 516806
 2nd Prize Rs. 250,000/- Each
 05 Prizes 381066 425087 796229 799273 844138
 (2400 Prizes of Rs.1250/- Each)
 Page 1/4
000133 025485 046388
"""

LABELLED_AFTER = """
PART-II Page No.(1)
 100TH DRAW OF RS.750/- DENOMINATION NATIONAL PRIZE BONDS HELD AT
"FAISALABAD ON 15TH OCTOBER, 2024 - 1696 PRIZES OF RS.9,300/- EACH"
871778 First price 1,500,000
249962 Second price 500,000
000304 029762 062984
"""


def tiers(result):
    return {t: sorted(b for b, x in result.winners.items() if x == t) for t in (1, 2, 3)}


def test_modern_file():
    r = parse_draw(MODERN, 200)
    t = tiers(r)
    assert t[1] == ["408692"]
    assert len(t[2]) == 5
    assert t[3] == ["000666", "000802", "024639", "024910", "049987", "050510", "068619"]
    assert r.amounts == {1: 750_000, 2: 250_000, 3: 1250}
    assert r.draw_number == "108"


def test_premium_has_no_third_heading():
    r = parse_draw(PREMIUM, 40000)
    t = tiers(r)
    assert t[1] == ["835661"] and t[2] == ["005059", "205066", "733425"]
    assert t[3] == ["000098", "082425", "175639"]
    assert r.amount_from_file[3] is False  # filled later from a neighbouring draw


def test_numbers_on_heading_lines():
    t = tiers(parse_draw(INLINE, 100))
    assert t[1] == ["466105"]
    assert t[2] == ["257675", "395796", "788581"]
    assert t[3] == ["539463", "587808", "625435"]


def test_colon_style():
    r = parse_draw(COLON, 200)
    t = tiers(r)
    assert t[1] == ["516806"] and len(t[2]) == 5 and len(t[3]) == 3
    assert r.amounts[1] == 750_000


def test_prize_labels_after_third_heading():
    t = tiers(parse_draw(LABELLED_AFTER, 750))
    assert t[1] == ["871778"] and t[2] == ["249962"]
    assert t[3] == ["000304", "029762", "062984"]


def test_dropped_leading_zero_and_spaced_digits():
    text = "First Prize of Rs.1,500,000/-\n9 9 8 0 2 9\nSecond Prize of Rs.500,000/- each\n7447 827353\n"
    t = tiers(parse_draw(text, 750))
    assert t[1] == ["998029"] and t[2] == ["007447", "827353"]


def test_normalize_bond():
    assert normalize_bond(12345) == "012345"
    assert normalize_bond(12345.0) == "012345"
    assert normalize_bond(" 123-456 ") == "123456"
    assert normalize_bond("1234567") is None
    assert normalize_bond("abc") is None


def test_link_dates():
    assert str(_parse_link_date("15-12-2026", "x.txt")) == "2026-12-15"
    assert str(_parse_link_date("100_170826_Txt", "x.txt")) == "2026-08-17"
    assert str(_parse_link_date("1500_161126_Text File", "x.txt")) == "2026-11-16"


def test_sheet_names():
    assert denomination_from_name("Rs 200") == 200
    assert denomination_from_name("Rs.1,500") == 1500
    assert denomination_from_name("Premium 25000") == 25000
    assert denomination_from_name("Sheet1") is None


def test_sample_round_trip():
    sheets = read_workbook(sample_workbook())
    assert [s.denomination for s in sheets] == [200, 750, 1500]
    assert sheets[0].bonds[0] == "012345"
