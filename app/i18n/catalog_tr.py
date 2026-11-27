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
        "+inf çıkıyor. Sıfır yayılım, değişkenliksiz bir prosese değil, neredeyse her zaman "
        "yetersiz ölçüm çözünürlüğüne ya da bir veri girişi sorununa işaret eder. 15 ya da "
        "daha fazla noktalık düz bir seri N7 kuralını da tetikler (art arda 15 nokta 1 sigma "
        "içinde): bu sinyal, özel neden aranmasını gerektiren bir proses kaymasını DEĞİL, "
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
    # ------------------------------------------------------------------
    # PDF raporları (app.reporting.pdf_report, app.reporting.study_pdf)
    # ------------------------------------------------------------------
    "pdf.truncated": " … [kısaltıldı, {n} karakter daha]",
    "pdf.kv.field": "Alan",
    "pdf.kv.value": "Değer",
    "pdf.cover.title": "SPC / Proses Yeterliliği Analiz Raporu",
    "pdf.cover.generated": "Rapor tarihi",
    "pdf.cover.sample_size": "Örneklem büyüklüğü (N)",
    "pdf.cover.stability": "Proses kararlılığı",
    "pdf.cover.cpk": "Cpk (alt grup içi)",
    "pdf.cover.ppk": "Ppk (genel)",
    "pdf.cover.stab.not_assessed": "DEĞERLENDİRİLMEDİ",
    "pdf.cover.stab.stable": "KARARLI",
    "pdf.cover.stab.unstable": "KARARSIZ",
    "pdf.cover.executive_summary": "Yönetici özeti",
    "pdf.cover.stability_caution": (
        "<font color='{red}'><b>Kararlılık uyarısı:</b> proses istatistiksel kontrol "
        "altında değil. Bu rapordaki yeterlilik ve performans indeksleri değiştirilmeden "
        "verilmiştir, ancak özel nedenler giderilene kadar prosesin gelecekteki "
        "performansının güvenilir kanıtı olarak yorumlanmamalıdır.</font>"
    ),
    "pdf.cover.severity": (
        "Genel yorum önem düzeyi: <b>{severity}</b>. İstatistiksel tespitlerin ve "
        "mühendislik önerilerinin tamamı 5. ve 6. bölümlerdedir."
    ),
    "pdf.meth.h": "1. Veri ve Yöntem",
    "pdf.meth.observations": "Analiz edilen gözlem",
    "pdf.meth.n_subgroups": "Alt grup sayısı",
    "pdf.meth.nominal": "Nominal / hedef",
    "pdf.meth.unit": "Ölçü birimi",
    "pdf.meth.spec_type": "Spesifikasyon türü",
    "pdf.meth.two_sided": "iki taraflı",
    "pdf.meth.one_sided": "tek taraflı",
    "pdf.meth.excluded_h": "Analiz dışı bırakılan gözlemler",
    "pdf.meth.excluded_more": (
        "… ve listelenmeyen {hidden} not daha (hepsi yukarıdaki tabloda sayılmıştır)."
    ),
    "pdf.desc.h": "2. Tanımlayıcı İstatistikler",
    "pdf.desc.none": "Tanımlayıcı istatistikler verilmedi.",
    "pdf.desc.mean": "Ortalama",
    "pdf.desc.median": "Ortanca",
    "pdf.desc.std": "Standart sapma (s)",
    "pdf.desc.variance": "Varyans",
    "pdf.desc.min": "En küçük değer",
    "pdf.desc.max": "En büyük değer",
    "pdf.desc.range": "Aralık",
    "pdf.desc.note": (
        "Örneklem istatistikleri Bessel düzeltmesiyle (ddof = 1) hesaplanmıştır. Değerler "
        "gösterim için yuvarlanmıştır; bütün hesaplar tam duyarlıkla yapılır."
    ),
    "pdf.spc.h": "3. SPC Analizi",
    "pdf.spc.not_assessed": "Bu analizde proses kararlılığı değerlendirilmedi.",
    "pdf.spc.stable": (
        "<font color='{green}'><b>Proses istatistiksel olarak KARARLI</b>: kontrol "
        "kuralı ihlali tespit edilmedi.</font>"
    ),
    "pdf.spc.unstable": (
        "<font color='{red}'><b>Proses istatistiksel olarak KARARSIZ</b>: {n} ihlal; "
        "tetiklenen kurallar: {rules}.</font>"
    ),
    "pdf.spc.cl": "Merkez çizgisi (CL)",
    "pdf.spc.ucl": "Üst kontrol limiti (UCL)",
    "pdf.spc.lcl": "Alt kontrol limiti (LCL)",
    "pdf.spc.points": "Çizilen nokta sayısı",
    "pdf.spc.beyond": "Limit dışındaki nokta sayısı",
    "pdf.spc.violations_h": "Kural ihlalleri",
    "pdf.spc.no_violations": "SPC kural ihlali tespit edilmedi.",
    "pdf.viol.rule_id": "Kod",
    "pdf.viol.rule_name": "Kural adı",
    "pdf.viol.rule_set": "Kural takımı",
    "pdf.viol.direction": "Yön",
    "pdf.viol.affected": "Etkilenen gözlemler",
    "pdf.viol.explanation": "Açıklama",
    "pdf.viol.more": " … (+{n} tane daha)",
    "pdf.cap.h": "4. Yeterlilik ve Performans",
    "pdf.cap.important": (
        "<font color='{red}'><b>Önemli:</b> proses kararsız; aşağıdaki indeksler "
        "gelecekteki performansın güvenilir kanıtı değildir (bkz. 3. bölüm).</font>"
    ),
    "pdf.cap.within_h": "Alt grup içi yeterlilik (kısa dönem)",
    "pdf.cap.within_note": (
        "Yalnız alt grup içi değişkenlikten tahmin edilir: proses hiç kaymasaydı sahip "
        "olacağı doğal yeterlilik. Yanıtlanan soru: <i>kararlı proses spesifikasyonu "
        "karşılayabilir mi?</i>"
    ),
    "pdf.cap.no_within": (
        "Bu veri yapısı için alt grup içi sigma elde edilemedi; Cp/Cpk raporlanmıyor."
    ),
    "pdf.cap.sigma_within": "sigma (alt grup içi)",
    "pdf.cap.zbench_within": "Sigma seviyesi / Z-bench (alt grup içi)",
    "pdf.cap.dpmo_within": "DPMO (alt grup içi)",
    "pdf.cap.overall_h": "Genel proses performansı (uzun dönem)",
    "pdf.cap.overall_note": (
        "Alt gruplar arası kayma ve seviye değişimleri dahil, bütün gözlemlerin toplam "
        "değişkenliğinden tahmin edilir. Yanıtlanan soru: <i>proses çalışmanın tamamı "
        "boyunca gerçekte nasıl bir performans gösterdi?</i>"
    ),
    "pdf.cap.sigma_overall": "sigma (genel)",
    "pdf.cap.zbench_overall": "Sigma seviyesi / Z-bench (genel)",
    "pdf.cap.dpmo_overall": "DPMO (genel)",
    "pdf.cap.ci_h": "Cpk güven aralığı",
    "pdf.cap.ci": (
        "Yaklaşık {conf} güven aralığı: [{lower}; {upper}] (Bissell 1990 / Montgomery "
        "büyük örneklem normal yaklaşımı: <b>kesin bir aralık değildir</b>)."
    ),
    "pdf.cap.warnings_h": "Güvenilirlik uyarıları",
    "pdf.norm.label": "Normallik:",
    "pdf.norm.not_rejected": "reddedilmedi",
    "pdf.norm.rejected": "REDDEDİLDİ",
    "pdf.norm.untestable": "test edilemedi",
    "pdf.concl.h": "5. İstatistiksel Tespitler",
    "pdf.concl.note": (
        "Kural tabanlı, deterministik yorum motorunun ürettiği olgusal ifadeler. "
        "Sayıların ne söylediğini anlatır; öneri içermez."
    ),
    "pdf.concl.code": "Kod",
    "pdf.concl.topic": "Konu",
    "pdf.concl.severity": "Önem",
    "pdf.concl.text": "Tespit",
    "pdf.rec.h": "6. Mühendislik Önerileri",
    "pdf.rec.note": (
        "Belirlenen durumlara bağlı önerilen işlemler. Bunlar <b>istatistiksel olgu "
        "değil</b>, mühendislik değerlendirmesidir; her biri kendisini tetikleyen tespiti "
        "belirtir."
    ),
    "pdf.rec.none": "Belirli bir işlem önerilmiyor.",
    "pdf.rec.code": "Kod",
    "pdf.rec.trigger": "Tetikleyen",
    "pdf.rec.severity": "Önem",
    "pdf.rec.text": "Önerilen işlem",
    "pdf.app.h": "7. Teknik Ek",
    "pdf.app.intro": (
        "Kontrollü yöntemin tamamı (bu analizde kullanılan her formül, sabit, varsayım, "
        "kural seçeneği ve kaynak) <b>docs/FORMULAS.md</b> proje belgesinde tutulur. Tek "
        "yetkili kaynak o belgedir; bu ek, raporu okurken gereken kuralları özetler ve "
        "formül türetimlerini bilerek yinelemez."
    ),
    "pdf.app.sigmas": (
        "<b>Cp/Cpk ile Pp/Ppk:</b> Cp/Cpk alt grup içi (kısa dönem) sigmayı kullanır "
        "(veri yapısına göre R̄/d2, S̄/c4, birleştirilmiş standart sapma ya da MR̄/d2); "
        "Pp/Ppk bütün gözlemlerin genel (uzun dönem) örneklem standart sapmasını kullanır. "
        "İkisi hiçbir zaman birbirinin yerine kullanılmaz."
    ),
    "pdf.app.stability_first": (
        "<b>Önce kararlılık, sonra yeterlilik:</b> SPC kontrol kuralları yeterlilikten "
        "önce değerlendirilir. Kararsız bir proseste hesaplanan yeterlilik indeksleri "
        "raporlanır, ancak açık bir uyarıyla birlikte."
    ),
    "pdf.app.limits": (
        "<b>Kontrol limitleri:</b> yayımlanmış kontrol grafiği sabitlerinden (Montgomery "
        "Ek VI / ASTM STP-15D) doğrulanmış limit hesaplayıcılarıyla bulunan Shewhart "
        "3 sigma limitleri."
    ),
    "pdf.app.run_rules": (
        "<b>Koşu kuralları:</b> Western Electric (4 kural) ve Nelson (8 kural), kanonik "
        "koşu uzunluklarıyla ayrı takımlar olarak uygulanır (ör. WE4 = aynı tarafta "
        "8 nokta; Nelson N2 = 9)."
    ),
    "pdf.app.ci": (
        "<b>Cpk güven aralığı:</b> Bissell (1990) / Montgomery denklem {eq} büyük "
        "örneklem normal yaklaşımı; yapısı gereği yaklaşıktır, normal dağılmayan ya da "
        "kararsız veride geçersizdir (uyarılar eklenir)."
    ),
    "pdf.app.bands": (
        "<b>Yeterlilik kategorileri</b> (yetersiz &lt; {marginal_min} ≤ sınırda &lt; "
        "{capable_min} ≤ yeterli &lt; {excellent_min} ≤ mükemmel) ayarlanabilir mühendislik "
        "yorum kurallarıdır, evrensel istatistik yasaları değildir."
    ),
    "pdf.app.zero_variation": (
        "<b>Sıfır değişkenlik:</b> indeksler ölçüm cihazı çözünürlüğü uyarısıyla birlikte "
        "+inf olarak raporlanır; hiçbir zaman sessizce atılmaz."
    ),
    "pdf.app.references": "Başlıca kaynaklar: ",
    "pdf.calc.h": "8. Hesap Dökümü",
    "pdf.calc.intro": (
        "Raporlanan her indeks: formülü, girdileri yerine konmuş hâli ve kaynağı. Sayılar "
        "{digits} anlamlı basamakla gösterilmiştir; sonuçlar tam duyarlıkla hesaplanır. "
        "Hesap adımları İngilizce gösterilmiştir; bu ekte ondalık ayırıcı noktadır ve "
        "binlik ayırıcı kullanılmaz."
    ),
    "pdf.calc.quantity": "Büyüklük",
    "pdf.calc.formula": "Formül",
    "pdf.calc.numbers": "Sayılarla",
    "pdf.calc.value": "Değer",
    "pdf.calc.source": "Kaynak",
    # Çalışma raporu (app.reporting.study_pdf)
    "pdf.study.title": "Proses Yeterlilik Çalışması",
    "pdf.study.unnamed": "(adsız)",
    "pdf.study.page": "Sayfa {n}",
    "pdf.study.summary_h": "Özet",
    "pdf.study.summary_note": (
        "Sıralama en kötüden başlar: önce duruma, sonra Cpk ve Ppk'den küçük olanına göre. "
        "Cp/Cpk alt grup içi sigmayı, Pp/Ppk genel sigmayı kullanır."
    ),
    "pdf.study.rounding": (
        "İndeksler gösterim için yuvarlanmıştır. Durum, yuvarlanmamış indekslere göre "
        "belirlenir: {raw} değeri {shown} olarak görünür, ama {limit} sınırının altındadır."
    ),
    "pdf.study.col.name": "Karakteristik",
    "pdf.study.col.unit": "Birim",
    "pdf.study.col.chart": "Grafik",
    "pdf.study.col.stable": "Kararlı",
    "pdf.study.col.status": "Durum",
    "pdf.study.col.note": "Not",
    "pdf.study.yes": "evet",
    "pdf.study.no": "hayır",
    "pdf.study.dropped.one": "{k} eksik alt grup analiz dışı bırakıldı",
    "pdf.study.dropped.many": "{k} eksik alt grup analiz dışı bırakıldı",
    "pdf.study.small_sample": "küçük örneklem (n = {n})",
    "pdf.study.more.notes": "… ve listelenmeyen {n} not daha.",
    "pdf.study.more.columns": "… ve listelenmeyen {n} sütun daha.",
    "pdf.study.more.characteristics": "… ve listelenmeyen {n} karakteristik daha.",
    "pdf.study.part_id": "Parça numarası",
    "pdf.study.customer": "Müşteri",
    "pdf.study.prepared_by": "Hazırlayan",
    "pdf.study.source_file": "Kaynak dosya",
    "pdf.study.characteristics": "Karakteristik sayısı",
    "pdf.study.unspecified": "Spesifikasyonu olmayan sütunlar",
    "pdf.study.loader_notes": "Dosyalar okunurken alınan notlar",
    "pdf.study.notes_h": "Notlar",
    "pdf.study.not_analysed_h": "Analiz edilemeyenler",
    "pdf.study.failed_intro": (
        "Bu karakteristiklerin spesifikasyonu var, ancak analiz edilemediler:"
    ),
    "pdf.study.no_reason": "Neden belirtilmedi.",
    "pdf.study.unspecified_intro": (
        "Bu veri sütunlarının spesifikasyon tablosunda satırı yok; analiz edilmediler:"
    ),
    "pdf.study.loader_intro": (
        "Veri ve spesifikasyon dosyaları okunurken fark edilenler (kesin olarak "
        "okunamayan değerler, yok sayılan sütunlar, hatalı satırlar)."
    ),
    "pdf.study.status": "Durum:",
    # Çalışmada bir karakteristiğin durumu (StudyStatus.value), en kötüden
    "status.failed": "Analiz edilemedi",
    "status.indeterminate": "Değerlendirilemedi",
    "status.unstable": "Kararsız",
    "status.not_capable": "Yetersiz",
    "status.marginal": "Sınırda",
    "status.capable": "Yeterli",
    # Rapor bilgi satırları (app.reporting.bundle)
    "meta.characteristic": "Karakteristik",
    "meta.unit": "Birim",
    "meta.part_id": "Parça numarası",
    "meta.machine": "Makine",
    "meta.operator": "Operatör",
    "meta.timestamp": "Tarih ve saat",
    "meta.source_file": "Kaynak dosya",
    "meta.notes": "Notlar",
    "meta.data_regime": "Veri yapısı",
    "meta.chart_type": "Kontrol grafiği",
    "meta.subgroup_size": "Alt grup büyüklüğü (n)",
    "meta.n_subgroups": "Alt grup sayısı",
    "meta.within_estimator": "Alt grup içi sigma tahmincisi",
    "meta.rule_set": "SPC kural takımı",
    "meta.control_limits": "Kontrol limitleri",
    "meta.n_input_rows": "Girdi satırı",
    "meta.n_used": "Kullanılan gözlem",
    "meta.n_excluded": "Analiz dışı bırakılan gözlem",
    # Raporlarda görünen enum değerleri
    "regime.subgrouped": "alt gruplu",
    "regime.individuals": "tekil ölçümler",
    "regime.unordered": "sırasız",
    "estimator.auto": "otomatik",
    "estimator.rbar_d2": "R̄/d2",
    "estimator.sbar_c4": "S̄/c4",
    "estimator.pooled": "birleştirilmiş standart sapma",
    "estimator.mr_d2": "MR̄/d2",
    "rule_set.western_electric": "Western Electric",
    "rule_set.nelson": "Nelson",
    "rule_set.all": "tümü (Western Electric ve Nelson)",
    "direction.upper": "üst",
    "direction.lower": "alt",
    "direction.up": "artan",
    "direction.down": "azalan",
    "direction.none": "yönsüz",
    "severity.info": "bilgi",
    "severity.notice": "dikkat",
    "severity.warning": "uyarı",
    "severity.critical": "kritik",
    "severity_upper.info": "BİLGİ",
    "severity_upper.notice": "DİKKAT",
    "severity_upper.warning": "UYARI",
    "severity_upper.critical": "KRİTİK",
    "topic.stability": "kararlılık",
    "topic.capability": "yeterlilik",
    "topic.performance": "performans",
    "topic.centering": "merkezleme",
    "topic.within_vs_overall": "Cpk ile Ppk",
    "topic.spec_margin": "tolerans payı",
    "topic.one_sided_spec": "tek taraflı",
    "topic.sample_size": "örneklem",
    "topic.normality": "normallik",
    "topic.confidence_interval": "güven aralığı",
    "topic.rule_violations": "kural ihlali",
    "topic.zero_variation": "sıfır değişkenlik",
    "topic.sigma_level": "sigma seviyesi",
    "topic.independence": "bağımsızlık",
    "topic.measurement_system": "ölçüm sistemi",
    "topic.discrimination": "ayırt etme",
    "topic.measurement_consistency": "ölçüm tutarlılığı",
    # Koşu kuralları (app.spc.rules): kural kimliğine göre ad ve sabit tanım
    "rule.WE1.name": "3 sigma dışında bir nokta",
    "rule.WE1.text": (
        "Bir nokta kontrol limitlerinin (3 sigma) dışında; tek bir nokta bile özel bir "
        "nedene işaret eder."
    ),
    "rule.WE2.name": "Art arda 3 noktadan 2'si 2 sigma dışında (aynı tarafta)",
    "rule.WE2.text": (
        "Art arda 3 noktadan 2'si merkez çizgisinin aynı tarafında, 2 sigma dışında."
    ),
    "rule.WE3.name": "Art arda 5 noktadan 4'ü 1 sigma dışında (aynı tarafta)",
    "rule.WE3.text": (
        "Art arda 5 noktadan 4'ü merkez çizgisinin aynı tarafında, 1 sigma dışında."
    ),
    "rule.WE4.name": "Merkez çizgisinin aynı tarafında art arda 8 nokta",
    "rule.WE4.text": "Art arda 8 ya da daha fazla nokta merkez çizgisinin aynı tarafında.",
    "rule.N1.name": "3 sigma dışında bir nokta",
    "rule.N1.text": (
        "Bir nokta kontrol limitlerinin (3 sigma) dışında; tek bir nokta bile özel bir "
        "nedene işaret eder."
    ),
    "rule.N2.name": "Merkez çizgisinin aynı tarafında art arda 9 nokta",
    "rule.N2.text": "Art arda 9 ya da daha fazla nokta merkez çizgisinin aynı tarafında.",
    "rule.N3.name": "Art arda 6 nokta sürekli artıyor ya da azalıyor",
    "rule.N3.text": (
        "Art arda 6 ya da daha fazla nokta sürekli artıyor ya da azalıyor; bu bir eğilime "
        "işaret eder."
    ),
    "rule.N4.name": "Art arda 14 nokta sırayla artıp azalıyor",
    "rule.N4.text": (
        "Art arda 14 ya da daha fazla nokta sırayla bir yukarı bir aşağı gidiyor; bu aşırı "
        "ayara ya da sistematik bir salınıma işaret eder."
    ),
    "rule.N5.name": "Art arda 3 noktadan 2'si 2 sigma dışında (aynı tarafta)",
    "rule.N5.text": (
        "Art arda 3 noktadan 2'si merkez çizgisinin aynı tarafında, 2 sigma dışında."
    ),
    "rule.N6.name": "Art arda 5 noktadan 4'ü 1 sigma dışında (aynı tarafta)",
    "rule.N6.text": (
        "Art arda 5 noktadan 4'ü merkez çizgisinin aynı tarafında, 1 sigma dışında."
    ),
    "rule.N7.name": "Art arda 15 nokta merkez çizgisine göre 1 sigma içinde",
    "rule.N7.text": (
        "Art arda 15 ya da daha fazla nokta merkez çizgisine göre 1 sigma içinde; bu "
        "tabakalaşmaya ya da fazla geniş kontrol limitlerine işaret eder."
    ),
    "rule.N8.name": "Art arda 8 nokta, hiçbiri 1 sigma içinde değil",
    "rule.N8.text": (
        "Art arda 8 ya da daha fazla nokta merkez çizgisinin iki tarafında 1 sigma "
        "dışında ve hiçbiri C bölgesinde değil; bu karma bir dağılıma (iki dağılımın "
        "karışımına) işaret eder."
    ),
    # Kural ihlali satırı, ihlalin alanlarından kurulur
    "rule.row.beyond_upper": (
        "{chart}: {pos} numaralı nokta ({value}) UCL değerinin ({limit}) üstünde; kontrol "
        "limiti dışındaki tek bir nokta bile özel bir nedene işaret eder."
    ),
    "rule.row.beyond_lower": (
        "{chart}: {pos} numaralı nokta ({value}) LCL değerinin ({limit}) altında; kontrol "
        "limiti dışındaki tek bir nokta bile özel bir nedene işaret eder."
    ),
    "rule.row.other": "{chart}: {text} İhlale giren nokta sayısı: {n}.",
    # Kontrol grafiği metinleri (app.charts), ChartType değerine göre
    "chart.title.xbar_r": "X̄ grafiği (X̄-R)",
    "chart.title.xbar_s": "X̄ grafiği (X̄-S)",
    "chart.title.r": "R grafiği",
    "chart.title.s": "S grafiği",
    "chart.title.individuals": "Tekil değerler grafiği (I-MR)",
    "chart.title.moving_range": "Hareketli aralık grafiği (I-MR)",
    "chart.x.subgroup": "Alt grup",
    "chart.x.observation": "Gözlem",
    "chart.y.xbar_r": "Alt grup ortalaması",
    "chart.y.xbar_s": "Alt grup ortalaması",
    "chart.y.r": "Alt grup aralığı",
    "chart.y.s": "Alt grup standart sapması",
    "chart.y.individuals": "Tekil değer",
    "chart.y.moving_range": "Hareketli aralık",
    "chart.legend.in_control": "Kontrol içindeki gözlem",
    "chart.legend.beyond": "Kontrol limiti dışında",
    "chart.legend.rule": "Kural ihlali",
    # Analiz dışı bırakma notları (app.services.reporting)
    "note.row": "Satır {row}: {reason}",
    "note.reason.missing": "Boş ya da eksik değer.",
    "note.reason.non_numeric": "Sayı olarak okunamadı: {raw}.",
    "note.reason.non_finite": "Değer sonsuz (geçerli bir ölçüm değil).",
    "note.dropped_subgroup": (
        "Satır {first}-{last}: alt grup eksik olduğu için analiz dışı bırakıldı."
    ),
    # Güvenilirlik uyarıları (app.capability.guards), ReliabilityWarning.code'a göre
    "warn.small_sample": (
        "Yalnız {n} gözlem (< {min_n}). Bu örneklem büyüklüğünde yeterlilik indekslerinin "
        "örnekleme değişkenliği yüksektir; indeksler kesin değil, yol gösterici olarak "
        "değerlendirilmelidir."
    ),
    "warn.few_subgroups": (
        "Yalnız {n} alt grup (< {min_n}). Alt grup içi sigma tahminine ve kararlılık "
        "değerlendirmesine güvenmek için rasyonel alt grup sayısı az."
    ),
    "warn.zero_variation": (
        "Gözlenen değişkenlik sıfır: yeterlilik indeksleri +inf olarak raporlanıyor. Bu "
        "durum gerçek bir prosesten değil, neredeyse her zaman ölçüm çözünürlüğünden ya "
        "da veri girişinden kaynaklanır; ölçüm cihazı ve veriler doğrulanmalıdır."
    ),
    "warn.non_normal": (
        "Normallik reddedildi. Cp/Cpk/Pp/Ppk değerlerinin PPM'e çevrilmesi ve Cpk güven "
        "aralığı normal dağılımı varsayar; bu veriler için olasılık yorumları güvenilir "
        "değildir. Normallik varsaymayan Pp/Ppk ve PPM için uygulamanın normal olmayan "
        "dağılım sayfası ('Capability, non-normal': uydurulmuş dağılımda yüzdelik yöntemi "
        "ya da Box-Cox) kullanılmalıdır."
    ),
    "warn.stability_not_verified": (
        "Proses kararlılığı doğrulanmadı (SPC kontrol kuralları değerlendirilmedi). "
        "Yeterlilik indeksleri yalnız istatistiksel olarak kararlı bir proses için "
        "güvenilirdir; bu sayılar aktarılmadan önce kararlılık doğrulanmalıdır."
    ),
    "warn.unstable_process": (
        "Proses istatistiksel olarak KARARSIZ: SPC kontrol kuralları kontrol dışı "
        "sinyaller tespit etti{detail}. Yeterlilik/performans indeksleri kararlı ve "
        "öngörülebilir bir proses varsayar; bu yüzden bu sayılar prosesin yeterli "
        "olduğunu GÖSTERMEZ: kararsız bir proseste yüksek Cpk güvenilir değildir. İndeksler "
        "değiştirilmeden verilmiştir; özel nedenler araştırılıp giderilmeli, ardından "
        "yeterlilik yeniden değerlendirilmelidir."
    ),
    "warn.detail": " ({items})",
    "warn.detail.location": "konum grafiği: {rules}",
    "warn.detail.dispersion": "yayılım grafiği: {rules}",
    "warn.detail.rules": "kurallar: {rules}",
    # Yeterlilik katmanının kodsuz serbest metinleri (app.capability)
    "src.ci.small_sample": (
        "Küçük örneklem (N={n} < 30): bu asimptotik aralık yalnız kaba bir yaklaşımdır ve "
        "olması gerekenden dar olabilir."
    ),
    "src.ci.within_dof": (
        "Cpk alt grup içi bir sigma tahmincisi kullandığından etkin serbestlik derecesi "
        "N-1'den farklıdır; bu aralık yalnız birinci dereceden bir yaklaşımdır."
    ),
    "src.ci.non_normal": (
        "Bu veriler için normallik reddedildi; normal dağılım teorisine dayanan aralık "
        "geçerli değildir ve kesin bir aralık olarak okunmamalıdır."
    ),
    "src.ci.unstable": (
        "Proses kararlılığı teyit edilmedi; aralık, kontrol altında ve kararlı bir proses "
        "varsayar."
    ),
    "src.norm.too_few": "Normallik testi için gözlem sayısı çok az (n < 3).",
    "src.norm.zero_variance": "Varyans sıfır: normallik tanımsız ve test edilemez.",
    "src.norm.failed": "Shapiro-Wilk testi çalıştırılamadı: {error}.",
    "src.norm.rejects": (
        "Shapiro-Wilk normalliği reddediyor (p={p} < {alpha}); yeterliliğin PPM'e "
        "çevrilmesi ve Cpk güven aralığı normalliği varsayar, bu yüzden güvenilir "
        "sayılmamalıdır."
    ),
    "src.norm.not_rejected": "Shapiro-Wilk normalliği reddetmiyor (p={p}).",
    # Komut satırı (app.cli): ilerleme ve sonuç satırları
    "cli.progress.one": "{k} karakteristik analiz ediliyor ve rapor yazılıyor…",
    "cli.progress.many": "{k} karakteristik analiz ediliyor ve rapor yazılıyor…",
    "cli.report": "Rapor: {path}",
    "cli.summary": "Özet:  {path}",
    "cli.more_warnings": "… ve {more} uyarı daha; hepsi raporda.",
    "cli.more_warnings.partly": (
        "… ve burada gösterilmeyen {more} uyarı daha; bunların {not_in_report} tanesi "
        "raporda da yok."
    ),
    "cli.nothing": "Hiçbir şey analiz edilemedi.",
    "cli.failed": (
        "Toplam {total} karakteristikten {failed} tanesi analiz edilemedi; nedenler "
        "raporda listeleniyor."
    ),
}
