"""Okulun OYSS ayarları (19.12.2026, kullanıcı kararı).

Bakanlık takviminin okula uygulanışındaki üç varsayılan — tek ve iki sınavlı günün
ders saatleri, OYSS dersinin ders havuzundaki karşılığı — okuldan okula değiştiği için
AYARDIR (`SchoolConfig.oyss_settings`). Ayar boşken davranış eskisiyle birebirdir
(`test_oyss_takvim.py` onu kilitler); burada yalnız ayarın etkisi sınanır.
"""

from __future__ import annotations

from datetime import date

import pytest
from django.core.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.dersler.models import Course
from apps.okul.models import ClassSection, SchoolConfig
from apps.sinav import services_calendar as takvim
from apps.sinav.models import ExamCalendar, ExamCalendarEntry
from apps.sinav.tests.oturum_yardim import ders, donem, sube

pytestmark = pytest.mark.django_db

HAFTA = (date(2026, 11, 2), date(2026, 11, 13))


def _okul(*duzeyler: int, **ayar: object) -> dict[int, ClassSection]:
    SchoolConfig.objects.create(
        pk=SchoolConfig.SINGLETON_PK, exam_period_nos=[1, 2, 3, 4, 5, 6], **ayar
    )
    return {duzey: sube(duzey, "A", students=2, start_no=duzey * 100) for duzey in duzeyler}


def _takvim() -> ExamCalendar:
    bas, bit = HAFTA
    return takvim.create_exam_calendar(
        semester_id=donem().pk, round=1, start_date=bas, end_date=bit
    )


def _yer(calendar: ExamCalendar, course: Course, level: int) -> tuple[date | None, int | None]:
    girdi = ExamCalendarEntry.objects.get(calendar=calendar, course=course, level=level)
    return girdi.placed_date, girdi.period_no


def _satir(ayarlar: dict[str, object], level: int, ad: str) -> dict[str, object]:
    satirlar = ayarlar["rows"]
    assert isinstance(satirlar, list)
    return next(s for s in satirlar if s["level"] == level and s["course_name"] == ad)


def test_ayar_bosken_bakanlik_kurali_ve_kendiliginden_eslesme_gorunur() -> None:
    _okul(9)
    ders("Biyoloji", levels=[9])
    dil = ders("Birinci Yabancı Dil", levels=[9])
    calendar = _takvim()

    ayarlar = takvim.oyss_settings(calendar)

    assert (ayarlar["single_period"], ayarlar["double_periods"]) == (2, [2, 4])
    assert (ayarlar["default_single_period"], ayarlar["default_double_periods"]) == (2, [2, 4])
    assert ayarlar["period_options"] == [1, 2, 3, 4, 5, 6, 7, 8]
    ingilizce = _satir(ayarlar, 9, "İngilizce")
    assert ingilizce["course_id"] is None
    assert (ingilizce["default_course_id"], ingilizce["default_course_name"]) == (
        dil.pk,
        "Birinci Yabancı Dil",
    )
    secenekler = ingilizce["options"]
    assert isinstance(secenekler, list)
    assert {"id": dil.pk, "name": "Birinci Yabancı Dil"} in secenekler
    # Havuzda karşılığı olmayan ders de listelenir: okul elle bağlayabilsin.
    assert _satir(ayarlar, 9, "Matematik")["default_course_id"] is None
    assert takvim.oyss_band(calendar)["oyss_info"]["customized"] is False


def test_ders_saati_ayari_yerlestirmeyi_ve_kural_cumlesini_degistirir() -> None:
    _okul(9, oyss_settings={"single_period": 3, "double_periods": [1, 5]})
    biyoloji = ders("Biyoloji", levels=[9])
    kimya = ders("Kimya", levels=[9])
    tarih = ders("Tarih", levels=[9])
    cografya = ders("Coğrafya", levels=[9])

    calendar = _takvim()

    assert _yer(calendar, biyoloji, 9) == (date(2026, 11, 3), 3)
    assert _yer(calendar, kimya, 9) == (date(2026, 11, 4), 1)
    assert _yer(calendar, tarih, 9) == (date(2026, 11, 4), 5)
    # Güne özgü resmî saat (10 Kasım → 4) okul ayarından ETKİLENMEZ.
    assert _yer(calendar, cografya, 9) == (date(2026, 11, 10), 4)
    bilgi = takvim.oyss_band(calendar)["oyss_info"]
    assert bilgi["customized"] is True
    assert bilgi["notes"][0].startswith(
        "Günde tek sınav 3. ders saatinde, iki sınav 1. ve 5. ders saatlerinde uygulanır"
    )
    assert any("okulunuzun OYSS ayarı" in n for n in bilgi["notes"])


def test_uygulanmaz_isaretli_ders_plandan_duser_ve_yerlesmez() -> None:
    _okul(9)
    dil = ders("Birinci Yabancı Dil", levels=[9])
    biyoloji = ders("Biyoloji", levels=[9])
    anahtar = takvim.oyss_row_key(9, "İngilizce")
    config = SchoolConfig.load()
    config.oyss_settings = {"courses": {anahtar: 0}}
    config.save()

    calendar = _takvim()

    assert all(s["course_name"] != "İngilizce" for s in takvim.oyss_plan(calendar))
    assert _yer(calendar, dil, 9) == (None, None)  # girdi havuzda, okul kendi tarihine koyar
    assert _yer(calendar, biyoloji, 9) == (date(2026, 11, 3), 2)
    # Ayar penceresi satırı göstermeye devam eder — geri alınabilsin.
    assert _satir(takvim.oyss_settings(calendar), 9, "İngilizce")["course_id"] == 0


def test_elle_eslestirilen_ders_kendiliginden_eslesmenin_yerine_gecer() -> None:
    _okul(9)
    matematik = ders("Matematik", levels=[9])
    temel = ders("Temel Matematik", levels=[9])
    calendar = _takvim()
    assert _yer(calendar, matematik, 9) == (date(2026, 11, 5), 2)

    takvim.unplace_entry(
        ExamCalendarEntry.objects.get(calendar=calendar, course=matematik, level=9)
    )
    takvim.save_oyss_settings(
        calendar,
        {
            "single_period": 2,
            "double_periods": [2, 4],
            "courses": {takvim.oyss_row_key(9, "Matematik"): temel.pk},
        },
    )
    takvim.apply_oyss_schedule(calendar)

    assert _yer(calendar, temel, 9) == (date(2026, 11, 5), 2)
    assert _yer(calendar, matematik, 9) == (None, None)
    satir = _satir(takvim.oyss_settings(calendar), 9, "Matematik")
    assert (satir["course_id"], satir["default_course_id"]) == (temel.pk, matematik.pk)


def test_bayat_eslesme_kendiligindene_duser() -> None:
    """Seçilen ders sonradan o düzeyde okutulmaz olursa ayar sessizce yanlış derse
    bağlamaz: kendiliğinden eşleşme geri gelir."""
    _okul(9)
    matematik = ders("Matematik", levels=[9])
    eski = ders("Temel Matematik", levels=[10])  # 9. sınıfta okutulmuyor
    config = SchoolConfig.load()
    config.oyss_settings = {"courses": {takvim.oyss_row_key(9, "Matematik"): eski.pk}}
    config.save()

    calendar = _takvim()

    assert _yer(calendar, matematik, 9) == (date(2026, 11, 5), 2)


def test_kayit_dogrulamasi() -> None:
    _okul(9)
    matematik = ders("Matematik", levels=[9])
    onuncu = ders("Felsefe", levels=[10])
    calendar = _takvim()
    anahtar = takvim.oyss_row_key(9, "Matematik")
    temel = {"single_period": 2, "double_periods": [2, 4], "courses": {}}

    with pytest.raises(ValidationError, match="aynı ders saatinde"):
        takvim.save_oyss_settings(calendar, {**temel, "double_periods": [3, 3]})
    with pytest.raises(ValidationError, match="ders saati yok"):
        takvim.save_oyss_settings(calendar, {**temel, "single_period": 12})
    with pytest.raises(ValidationError, match="iki ders saati"):
        takvim.save_oyss_settings(calendar, {**temel, "double_periods": [2]})
    with pytest.raises(ValidationError, match="okutulan yazılı sınavlı bir ders"):
        takvim.save_oyss_settings(calendar, {**temel, "courses": {anahtar: onuncu.pk}})
    with pytest.raises(ValidationError, match="OYSS takviminde böyle bir sınav yok"):
        takvim.save_oyss_settings(calendar, {**temel, "courses": {"9:OLMAYAN DERS": matematik.pk}})
    assert SchoolConfig.load().oyss_settings == {}


def test_iki_sinav_ayni_derse_baglanamaz() -> None:
    """Bağlansaydı her "Takvime uygula" aynı girdiyi iki resmî gün arasında taşırdı."""
    _okul(9)
    biyoloji = ders("Biyoloji", levels=[9])
    kimya = ders("Kimya", levels=[9])
    calendar = _takvim()
    temel = {"single_period": 2, "double_periods": [2, 4]}
    bio, kim = (takvim.oyss_row_key(9, ad) for ad in ("Biyoloji", "Kimya"))

    with pytest.raises(ValidationError, match="Biyoloji ve Kimya sınavları aynı derse"):
        takvim.save_oyss_settings(calendar, {**temel, "courses": {bio: kimya.pk}})
    assert SchoolConfig.load().oyss_settings == {}
    # Öteki sınav başka derse bağlanır ya da "uygulanmaz" denirse kabul edilir.
    takvim.save_oyss_settings(calendar, {**temel, "courses": {bio: kimya.pk, kim: 0}})
    takvim.save_oyss_settings(calendar, {**temel, "courses": {bio: kimya.pk, kim: biyoloji.pk}})


def test_sonradan_dogan_cakismada_elle_secim_kazanir() -> None:
    _okul(9)
    ders("Biyoloji", levels=[9])
    kimya = ders("Kimya", levels=[9])
    config = SchoolConfig.load()
    config.oyss_settings = {"courses": {takvim.oyss_row_key(9, "Biyoloji"): kimya.pk}}
    config.save()

    calendar = _takvim()

    assert _yer(calendar, kimya, 9) == (date(2026, 11, 3), 2)
    assert takvim.apply_oyss_schedule(calendar)["placed"] == []  # gidip gelmez
    plan = {s["course_name"]: s["status"] for s in takvim.oyss_plan(calendar)}
    assert (plan["Biyoloji"], plan["Kimya"]) == ("placed", "missing_course")


def test_varsayilan_degerler_kaydedilince_ayar_bos_kalir() -> None:
    """Varsayılanla aynı değer SAKLANMAZ: Bakanlık sonraki turda kuralı değiştirirse
    okul eski kurala kilitli kalmasın."""
    _okul(9)
    matematik = ders("Matematik", levels=[9])
    temel = ders("Temel Matematik", levels=[9])
    calendar = _takvim()
    anahtar = takvim.oyss_row_key(9, "Matematik")

    takvim.save_oyss_settings(
        calendar, {"single_period": 3, "double_periods": [2, 4], "courses": {anahtar: temel.pk}}
    )
    assert SchoolConfig.load().oyss_settings == {
        "single_period": 3,
        "courses": {anahtar: temel.pk},
    }

    # Kendiliğinden eşleşen dersi açıkça seçmek de "seçim yok" demektir.
    takvim.save_oyss_settings(
        calendar, {"single_period": 2, "double_periods": [2, 4], "courses": {anahtar: matematik.pk}}
    )
    assert SchoolConfig.load().oyss_settings == {}


def test_api_oyss_ayarlari_okuma_ve_yazma() -> None:
    _okul(9)
    ders("Biyoloji", levels=[9])
    calendar = _takvim()
    client = APIClient()
    url = f"/api/v1/exam-calendars/{calendar.pk}/oyss-settings/"

    okuma = client.get(url)
    assert okuma.status_code == 200
    assert okuma.data["single_period"] == 2

    yazma = client.patch(
        url, {"single_period": 4, "double_periods": [2, 4], "courses": {}}, format="json"
    )
    assert yazma.status_code == 200
    assert yazma.data["single_period"] == 4
    assert SchoolConfig.load().oyss_settings == {"single_period": 4}

    hatali = client.patch(
        url, {"single_period": 2, "double_periods": [4, 4], "courses": {}}, format="json"
    )
    assert hatali.status_code == 400
    assert "aynı ders saatinde" in hatali.data["message"]
