"""Turkish message catalogue.

Same keys and placeholders as :mod:`app.i18n.catalog_en` (checked by
``tests/test_i18n.py``). Terms follow the project's Turkish glossary: Cp, Cpk,
Pp, Ppk, PPM, USL, LSL, UCL, LCL, CL, X̄-R, X̄-S, I-MR, Nelson and sigma stay as
they are. Numbers arrive already formatted with the decimal comma, so a list
of two numbers is separated with a semicolon (``[1,42; 2,08]``).
"""

from __future__ import annotations

__all__ = ["CATALOG"]

_BAND_NOTE = (
    " (Kategori aralıkları istatistiksel bir yasa değil, mühendislikte kullanılan "
    "bir yorum kuralıdır.)"
)
_BANDS = {
    "inadequate": (
        "{label} = {value}; değer {marginal_min} sınırının altında: proses "
        "spesifikasyonu yeterli bir payla karşılamıyor." + _BAND_NOTE
    ),
    "marginal": (
        "{label} = {value}; değer [{marginal_min}; {capable_min}) aralığında, "
        "\"sınırda\" kategorisinde: güçlükle yeterli, güvenlik payı az." + _BAND_NOTE
    ),
    "capable": (
        "{label} = {value}; değer [{capable_min}; {excellent_min}) aralığında, "
        "\"yeterli\" kategorisinde: proses spesifikasyonu makul bir payla karşılıyor." + _BAND_NOTE
    ),
    "excellent": (
        "{label} = {value}; değer {excellent_min} ya da daha yüksek: proses "
        "spesifikasyonu geniş bir payla karşılıyor." + _BAND_NOTE
    ),
}

CATALOG: dict[str, str] = {
    # ------------------------------------------------------------------
    # Embedded fragments
    # ------------------------------------------------------------------
    "term.na": "—",
    "term.one_or_more_rules": "bir ya da daha fazla kural",
    "term.side.upper": "yalnız üst spesifikasyon limiti (USL) verilmiş",
    "term.side.lower": "yalnız alt spesifikasyon limiti (LSL) verilmiş",
    "term.cat.inadequate": "yetersiz",
    "term.cat.marginal": "sınırda",
    "term.cat.capable": "yeterli",
    "term.cat.excellent": "mükemmel",
    "term.cat.undefined": "tanımsız",
    "term.headline_stab.stable": "Proses kararlı",
    "term.headline_stab.not_assessed": "Proses kararlılığı değerlendirilmedi",
    "term.reason.none_recorded": "kaydedilmedi",
    "term.reason.not_recorded": "gerekçe yazılmadı",
    "term.limit.lsl": "LSL",
    "term.limit.usl": "USL",
    "term.limit.nominal": "Nominal",
    "term.chart.xbar_r": "X̄-R",
    "term.chart.xbar_s": "X̄-S",
    "term.chart.imr": "I-MR",
    # ------------------------------------------------------------------
    # Interpretation engine: headline
    # ------------------------------------------------------------------
    "headline.zero_variation": (
        "Gözlenen değişkenlik sıfır; yeterlilik indeksleri tanımsız (+inf). Yorumlamadan "
        "önce ölçüm cihazının çözünürlüğü ve veriler doğrulanmalıdır."
    ),
    "headline.unstable": (
        "Proses istatistiksel olarak KARARSIZ; yeterlilik indeksleri yine de verilmiştir, "
        "ancak proses kontrol altına alınana kadar gelecekteki performansın güvenilir "
        "kanıtı değildir."
    ),
    "headline.no_cpk": (
        "{stab}; alt grup içi yeterlilik (Cpk) değerlendirilmedi, bu veriler için yalnız "
        "genel performans (Ppk) raporlanıyor."
    ),
    "headline.cpk": "{stab}; değerlendirilen verilerde Cpk = {cpk} ({cat}).",
    # ------------------------------------------------------------------
    # Interpretation engine: statistical conclusions
    # ------------------------------------------------------------------
    "concl.stability_not_assessed": (
        "Proses kararlılığı değerlendirilmedi (SPC kontrol kuralı değerlendirmesi "
        "verilmedi). Yeterlilik indeksleri prosesin kararlı olduğunu varsayar; bu yüzden "
        "öngörü geçerlilikleri doğrulanmış değildir."
    ),
    "concl.process_unstable": (
        "Proses istatistiksel olarak KARARSIZ: SPC kontrol kuralları ({rule_ids}) kontrol "
        "dışı sinyaller tespit etti. Proses kontrol dışıyken yeterlilik ve performans "
        "indeksleri, prosesin gelecekteki performansının güvenilir kanıtı olarak "
        "YORUMLANMAMALIDIR. Sayısal indeksler aşağıda yine de verilmiştir, ancak proses "
        "kararlı hâle getirilene kadar güvenilir değildir."
    ),
    "concl.process_stable": (
        "Değerlendirilen kontrol grafiklerinde SPC kontrol kuralı ihlali yok; proses "
        "istatistiksel olarak kararlı. Bu nedenle yeterlilik indeksleri proses "
        "davranışının kanıtı olarak yorumlanabilir."
    ),
    "concl.zero_variation": (
        "Gözlenen değişkenlik sıfır; bu yüzden yeterlilik indeksleri matematiksel olarak "
        "+inf çıkıyor. Sıfır yayılım, gerçekten değişkenliksiz bir prosese değil, neredeyse "
        "her zaman yetersiz ölçüm çözünürlüğüne ya da bir veri girişi sorununa işaret eder. "
        "Ayrıca 15 ya da daha fazla noktalık düz bir seri N7 kontrol kuralını da tetikler "
        "(art arda 15 nokta 1 sigma içinde): sıfır değişkenlikli veride bu sinyal, prosesin "
        "kendisinde özel neden aranmasını gerektiren sıradan bir proses seviye değişimini DEĞİL, "
        "tabakalaşmayı / yetersiz ölçüm cihazı çözünürlüğünü gösterir."
    ),
    "concl.one_sided_spec": (
        "Karakteristiğin spesifikasyonu tek taraflı: {which}. Cp ve Pp iki limiti de "
        "gerektirdiği için tanımsızdır ve raporlanmaz; yeterlilik tek taraflı indeksle "
        "ifade edilir (duruma göre Cpk = Cpu ya da Cpl)."
    ),
    "concl.within_capability_not_assessed": (
        "Alt grup içi yeterlilik (Cp/Cpk) DEĞERLENDİRİLMEDİ: geçerli bir alt grup içi "
        "değişkenlik tahmini yoktu. Ölçümler üretim/zaman sırasında olmadığında ve "
        "rasyonel alt gruplama varsayılamadığında durum budur. Aşağıda yalnız genel "
        "performans (Pp/Ppk) raporlanmıştır; bu verilerden kısa dönem proses yeterliliği "
        "hakkında bir sonuç çıkarılamaz."
    ),
    "concl.capability_inadequate": _BANDS["inadequate"],
    "concl.capability_marginal": _BANDS["marginal"],
    "concl.capability_capable": _BANDS["capable"],
    "concl.capability_excellent": _BANDS["excellent"],
    "concl.performance_inadequate": _BANDS["inadequate"],
    "concl.performance_marginal": _BANDS["marginal"],
    "concl.performance_capable": _BANDS["capable"],
    "concl.performance_excellent": _BANDS["excellent"],
    "concl.off_center": (
        "Cpk ({cpk}), Cp değerinin ({cp}) belirgin biçimde altında ({gap} fark). Bu, "
        "prosesin doğası gereği fazla değişken olduğunu değil, proses ortalamasının "
        "spesifikasyon içinde merkezlenmemiş olduğunu gösterir."
    ),
    "concl.well_centered": (
        "Cpk ({cpk}), Cp değerine ({cp}) yakın; proses spesifikasyon içinde makul ölçüde "
        "merkezlenmiş."
    ),
    "concl.excessive_variation": (
        "Cp ({cp}) ve Cpk ({cpk}) değerlerinin ikisi de {limit} sınırının altında. Proses "
        "tam merkezlense bile yayılımı spesifikasyon için fazla geniş: sınırlayıcı etken "
        "merkezleme değil, proses değişkenliği (ya da dar tolerans)."
    ),
    "concl.long_term_drift": (
        "Genel performans Ppk ({ppk}), kısa dönem yeterlilik Cpk değerinden ({cpk}) "
        "belirgin biçimde kötü ({gap} fark). Alt grup içi değişkenlik toplam değişkenlikten "
        "küçük; bu durum, çalışma süresince alt gruplar arası kaymanın ya da seviye "
        "değişimlerinin belirtisidir."
    ),
    "concl.within_overall_consistent": (
        "Kısa dönem Cpk ({cpk}) ile uzun dönem Ppk ({ppk}) birbirine yakın; bu, davranışın "
        "tutarlı olduğunu ve çalışma süresince alt gruplar arası kaymanın az olduğunu gösterir."
    ),
    "concl.spec_margin_tight": (
        "Spesifikasyon genişliği ({width}), prosesin {k} sigmalık doğal bandından ({band}) "
        "dar; tolerans mevcut proses yayılımına göre sıkı."
    ),
    "concl.small_sample": (
        "Yalnız {n} gözlem kullanıldı (< {min_n}). Küçük örneklemlerden hesaplanan "
        "yeterlilik indekslerinin güven aralıkları geniştir ve bu indeksler yanıltıcı "
        "olabilir."
    ),
    "concl.few_subgroups": (
        "Yalnız {n} rasyonel alt grup kullanıldı (< {min_n}); alt grup içi sigma tahmini "
        "ve kararlılık değerlendirmesi sınırlı veriye dayanıyor."
    ),
    "concl.non_normal": (
        "Normallik testi normal dağılım varsayımını reddediyor. Cp/Cpk/Pp/Ppk ve bunlardan "
        "türetilen PPM ve sigma seviyesi değerleri normalliği varsayar; bu yüzden bu "
        "veriler için olasılık yorumları güvenilir değildir."
    ),
    "concl.cpk_confidence_interval": (
        "Cpk için yaklaşık {conf} güven aralığı [{lower}; {upper}]. Bu kesin bir aralık "
        "değil, büyük örneklem normal yaklaşımıdır; geçerli olması için varsayımlarının "
        "(normallik, kararlılık) sağlanması gerekir."
    ),
    "concl.rule_violations_detail": (
        "SPC kontrol kuralı ihlalleri tespit edildi: {rule_ids} (toplam {n} ihlal)."
    ),
    "concl.autocorrelated_observations.positive": (
        "Tekil ölçümler otokorelasyonlu: 1. gecikme otokorelasyonu r1 = {r1}; bu değer "
        "±{bound} sınırının dışında (bağımsız, {n} ölçümlük bir seri için yaklaşık {conf} "
        "güven sınırı). Ardışık ölçümler "
        "birbirine benziyor; bu yüzden hareketli aralık proses yayılımını olduğundan küçük "
        "gösteriyor: I-MR limitleri olması gerekenden dar ve kontrol dışı sinyaller yanlış "
        "alarm olabilir. Aynı alt grup içi (kısa dönem) sigmayı kullanan Cp/Cpk olduğundan "
        "yüksek çıkıyor."
    ),
    "concl.autocorrelated_observations.negative": (
        "Tekil ölçümler otokorelasyonlu: 1. gecikme otokorelasyonu r1 = {r1}; bu değer "
        "±{bound} sınırının dışında (bağımsız, {n} ölçümlük bir seri için yaklaşık {conf} "
        "güven sınırı). Ardışık ölçümler "
        "sırayla bir yukarı bir aşağı gidiyor; bu yüzden hareketli aralık proses yayılımını "
        "olduğundan büyük gösteriyor: I-MR limitleri olması gerekenden geniş ve gerçek "
        "sinyaller kaçırılabilir. Cp/Cpk olduğundan düşük çıkıyor."
    ),
    # ------------------------------------------------------------------
    # Interpretation engine: engineering recommendations
    # ------------------------------------------------------------------
    "rec.rec_investigate_stability": (
        "Yeterlilik iyileştirilmeden ya da bildirilmeden önce SPC sinyallerinin arkasındaki "
        "belirlenebilir (özel) nedenler araştırılıp giderilmelidir. Önce proses kararlı "
        "hâle getirilmeli, ardından yeterlilik kontrol altındaki verilerle yeniden "
        "değerlendirilmelidir."
    ),
    "rec.rec_verify_gauge": (
        "Ölçüm cihazının çözünürlüğü ve ham ölçüm kayıtları doğrulanmalıdır: sıfır "
        "değişkenlikten hesaplanan herhangi bir yeterlilik indeksine güvenmeden önce "
        "ölçümlerin yuvarlanmadığı ya da yinelenmediği teyit edilmelidir."
    ),
    "rec.rec_collect_ordered_data": (
        "Cp/Cpk değerlerini hesaplayabilmek ve kararlılığı değerlendirebilmek için ölçümler üretim/zaman sırasında ve "
        "rasyonel alt gruplarla toplanmalı (ya da sıranın böyle olduğu teyit edilmeli); "
        "böylece alt grup içi değişkenlik yalnız olağan nedenleri yansıtır."
    ),
    "rec.rec_investigate_centering": (
        "Potansiyel yeterlilik (Cp) yeterli, ancak proses merkezlenmemiş olduğu için bu "
        "yeterliliğe ulaşılamıyor. Prosesin hedef ayarı incelenmeli; yeterliliği geri "
        "kazanmak için proses ortalamasının spesifikasyon nominaline doğru kaydırılması "
        "değerlendirilmelidir."
    ),
    "rec.rec_reduce_variation": (
        "Potansiyel yeterliliğin kendisi yetersiz olduğundan, yalnız merkezleme ayarlarıyla "
        "proses yeterli hâle getirilemez. Olağan neden değişkenliği (takımlar, fikstürler, "
        "malzeme tutarlılığı, makine durumu) azaltılmalı ya da toleransın bu proses için "
        "ulaşılabilir olup olmadığı müşteriyle birlikte gözden geçirilmelidir."
    ),
    "rec.rec_review_specification": (
        "Proses değişkenliği ekipmanın gerçek yeterliliğini yansıtıyorsa, spesifikasyon "
        "genişliğinin proses için uygun olup olmadığı değerlendirilmelidir: ulaşılamayacak "
        "kadar dar bir tolerans proses kusuru değil, tasarım/toleranslandırma sorunudur."
    ),
    "rec.rec_investigate_drift": (
        "Proses kısa dönemde, uzun dönem davranışından daha dar bir yayılım gösteriyor. "
        "Alt gruplar arası değişkenliğin kaynakları araştırılmalıdır: takım aşınması ve "
        "ayar kayması, partiden partiye malzeme farkları, zaman içindeki "
        "makine/operatör/vardiya ya da ortam (sıcaklık/nem) etkileri."
    ),
    "rec.rec_collect_more_data": (
        "Kesin yeterlilik sonuçlarına varmadan önce ek rasyonel alt gruplar toplanmalıdır; "
        "daha büyük ve temsili bir örneklem, yeterlilik güven aralığını daraltır."
    ),
    "rec.rec_check_distribution": (
        "Normal dağılım teorisine dayanan yeterliliğe güvenmeden önce dağılımın davranışı "
        "incelenmelidir: karma dağılım, çarpıklık ya da doğal alt/üst sınır etkisi olup olmadığı kontrol "
        "edilmeli; dağılıma uygun bir yeterlilik yöntemi ya da doğrulanmış bir dönüşüm "
        "değerlendirilmelidir."
    ),
    "rec.rec_maintain": (
        "Proses kararlı ve yeterli. Mevcut kontroller sürdürülmeli; ileride oluşabilecek "
        "bir seviye değişiminin ya da kaymanın erken fark edilmesi için SPC izlemesine "
        "devam edilmelidir."
    ),
    "rec.rec_address_autocorrelation.positive": (
        "Ardışık parçaları birbirine bağlayan etken bulunmalıdır (takım aşınması, sıcaklık, "
        "malzeme partisi, prosesin değişme hızından daha sık örnekleme). Daha seyrek "
        "örnekleme ya da daha uzun bir zaman aralığını kapsayan alt grup ortalamalarının "
        "grafiğe dökülmesi bağımsızlığı geri getirir; aksi hâlde I-MR sinyalleri kesin "
        "sayılmamalı, ihtiyatla değerlendirilmelidir."
    ),
    "rec.rec_address_autocorrelation.negative": (
        "Her ölçümden sonra aşırı ayar yapılıp yapılmadığına ya da tek bir seride "
        "birleştirilmiş iki dönüşümlü akış (fikstürler, kalıp gözleri, iş milleri) olup "
        "olmadığına bakılmalı; her akış kendi grafiğinde izlenmelidir."
    ),
    # ------------------------------------------------------------------
    # Analysis service (app.services.analysis)
    # ------------------------------------------------------------------
    "analysis.err.too_few_values": "Analiz için en az 2 geçerli ölçüm gerekir; {n} ölçüm var.",
    "analysis.err.non_finite": (
        "Ölçüm serisinde hâlâ eksik ya da sonlu olmayan değerler var. Analizden önce "
        "veriler temizlenmelidir."
    ),
    "analysis.err.imr_too_few": "I-MR grafiği en az 2 gözlem gerektirir.",
    "analysis.warn.limits_imported": (
        "Kontrol limitleri dışarıdan alındı ve bu verilere uygulandı; limitler bu "
        "verilerden yeniden tahmin edilmedi."
    ),
    "analysis.warn.limits_imported_from.reading": (
        "Kontrol limitleri dışarıdan alındı ({n} ölçümden belirlenmiş) ve bu verilere "
        "uygulandı; limitler bu verilerden yeniden tahmin edilmedi."
    ),
    "analysis.warn.limits_imported_from.subgroup": (
        "Kontrol limitleri dışarıdan alındı ({n} alt gruptan belirlenmiş) ve bu verilere "
        "uygulandı; limitler bu verilerden yeniden tahmin edilmedi."
    ),
    "analysis.warn.limits_baseline.reading": (
        "Kontrol limitleri, ilk {first} ölçüm içindeki {k} ölçümden tahmin edildi (Faz I) "
        "ve {n} ölçümün tümüne uygulandı."
    ),
    "analysis.warn.limits_baseline.subgroup": (
        "Kontrol limitleri, ilk {first} alt grup içindeki {k} alt gruptan tahmin edildi "
        "(Faz I) ve {n} alt grubun tümüne uygulandı."
    ),
    "analysis.warn.point_excluded.reading": (
        "{pos} numaralı ölçüm kontrol limitlerinin hesabına alınmadı. Neden: {reason}."
    ),
    "analysis.warn.point_excluded.subgroup": (
        "{pos} numaralı alt grup kontrol limitlerinin hesabına alınmadı. Neden: {reason}."
    ),
    "analysis.warn.baseline_unstable.reading": (
        "Referans dönemi henüz kararlı değil: {k} sinyal bu dönemin içinde. Nedeni "
        "bulunmalı, bu ölçümler nedeni yazılarak hesap dışı bırakılmalı ve referans "
        "döneminde sinyal kalmayana kadar yeniden hesaplanmalıdır."
    ),
    "analysis.warn.baseline_unstable.subgroup": (
        "Referans dönemi henüz kararlı değil: {k} sinyal bu dönemin içinde. Nedeni "
        "bulunmalı, bu alt gruplar nedeni yazılarak hesap dışı bırakılmalı ve referans "
        "döneminde sinyal kalmayana kadar yeniden hesaplanmalıdır."
    ),
    "analysis.warn.unordered": (
        "Ölçümlerin üretim/zaman sırasında olduğu teyit EDİLMEDİ; bu yüzden sırasız bir "
        "örneklem olarak ele alındı: rasyonel alt gruplama varsayılamadığından Cp/Cpk "
        "(alt grup içi yeterlilik) raporlanmıyor ve kontrol grafikleri kararlılık değerlendirmesi "
        "olarak değil, yalnız bilgi için gösteriliyor. Pp/Ppk (genel performans) "
        "geçerliliğini koruyor. Tam SPC analizi için zaman sırası teyit edilmelidir."
    ),
    "analysis.warn.no_spec": (
        "Spesifikasyon limitleri verilmediği için yeterlilik/performans indeksleri "
        "hesaplanamıyor ve mühendislik yorumu yapılamıyor. SPC grafikleri ve kararlılık analizi yine de "
        "kullanılabilir."
    ),
    "phase.imported": "dışarıdan alındı (sabitlenmiş), bu verilerden yeniden tahmin edilmedi",
    "phase.baseline": "{nb} referans noktasından tahmin edildi, {n} noktanın tümüne uygulandı",
    "phase.left_out": "; referans hesabının dışında bırakılanlar: {items}",
    "phase.left_out_item": "{pos} ({reason})",
    # ------------------------------------------------------------------
    # Study service (app.services.study)
    # ------------------------------------------------------------------
    "study.err.not_a_number": "{label} sayı olmalı; verilen değer: {value}.",
    "study.err.unknown_chart": "Bilinmeyen kontrol grafiği: {chart}.",
    "study.err.subgroup_size": (
        "Alt grup büyüklüğü en az 1 olan bir tam sayı olmalı; verilen değer: {value}."
    ),
    "study.err.imr_subgroup": (
        "I-MR grafiği tekil ölçümlerle çalışır (alt grup büyüklüğü 1), ancak alt grup "
        "büyüklüğü {size} olarak verildi."
    ),
    "study.err.xbar_subgroup": (
        "{chart} grafiği en az 2 ölçümlük alt gruplar gerektirir, ancak alt grup "
        "büyüklüğü {size}."
    ),
    "study.err.duplicate": "'{name}' karakteristiği birden çok kez tanımlanmış.",
    "study.err.no_limits": (
        "'{name}' için spesifikasyon limiti verilmedi; LSL ya da USL'den en az biri gerekir."
    ),
    "study.err.invalid_spec_detail": "'{name}' spesifikasyonu geçerli değil: {detail}",
    "study.err.invalid_spec": "'{name}' spesifikasyonu geçerli değil.",
    "study.err.column_missing": "'{name}' sütunu veride bulunamadı.",
    "study.err.column_duplicate": "'{name}' sütunu veride birden çok kez geçiyor.",
    "study.err.no_complete_subgroup": (
        "'{name}' sütununda {n_valid} geçerli ölçüm var, ancak art arda {size} satırdan "
        "oluşan tam bir alt grup yok: her {size} satırlık blokta boş ya da geçersiz bir "
        "hücre var ya da blok sütunun sonunda yarım kalıyor."
    ),
    "study.err.no_characteristics": (
        "Hiç karakteristik tanımlanmadığı için analiz edilecek bir şey yok."
    ),
    "study.err.none_analysed": "Hiçbir karakteristik analiz edilemedi (toplam {n} karakteristik).",
}
