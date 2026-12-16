from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.infrastructure.datasource.scrapers.antara_news.antara_news_crawler import (
    AntaraNewsCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.berita_satu.beritasatu_crawler import (
    BeritaSatuCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.bisnis.bisnis_crawler import (
    BisnisCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.bloomberg_technoz.bloombergtechnoz_crawler import (
    BloombergTechnozCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.cnbc.cnbc_crawler import CNBCCrawler
from newscrawler.infrastructure.datasource.scrapers.cnn.cnn_crawler import CNNCrawler
from newscrawler.infrastructure.datasource.scrapers.emitennews.emitennews_crawler import (
    EmitennewsCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.idx_channel.idxchannel_crawler import (
    IdxChannelCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.inews.inews_crawler import (
    INewsCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.infobanknews.infobanknews_crawler import (
    InfobanknewsCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.detik.detik_crawler import (
    DetikCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.era_id.eraid_crawler import (
    EraIDCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.fortune_idn.fortuneidn_crawler import (
    FortuneIdnCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.idn_financials.idnfinancials_crawler import (
    IDNFinancialsCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.idntimes.idntimes_crawler import (
    IDNTimesCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.inilah.inilah_crawler import (
    InilahCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.investor_id.investorid_crawler import (
    InvestorIDCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.jpnn.jpnn_crawler import JPNNCrawler
from newscrawler.infrastructure.datasource.scrapers.katadata.katadata_crawler import (
    KatadataCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.kompas.kompas_crawler import (
    KompasCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.kontan.kontan_crawler import (
    KontanCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.kumparan.kumparan_crawler import (
    KumparanCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.liputan_enam.liputan_enam_crawler import (
    LiputanEnamCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.media_indonesia.mediaindonesia_crawler import (
    MediaIndonesiaCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.merdeka.merdeka_crawler import (
    MerdekaCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.metrotvnews.metrotvnews_crawler import (
    MetroTVNewsCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.okezone.okezone_crawler import (
    OkezoneCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.pikiran_rakyat.pikiran_rakyat_crawler import (
    PikiranRakyatCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.rri.rri_crawler import (
    RriCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.sindonews.sindonews_crawler import (
    SindonewsCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.suara_group.suara_crawler import (
    SuaraCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.suara_merdeka.suaramerdeka_crawler import (
    SuaraMerdekaCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.tempo.tempo_crawler import (
    TempoCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.tirto.tirto_crawler import (
    TirtoCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.tribun.tribun_crawler import (
    TribunCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.tvonenews.tvonenews_crawler import (
    TVOneNewsCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.viva.viva_crawler import VivaCrawler
from newscrawler.infrastructure.datasource.scrapers.warta_ekonomi.warta_ekonomi_crawler import (
    WartaEkonomiCrawler,
)

CRAWLER_DICT = {
    WebsiteName.SINDONEWS.value: SindonewsCrawler(),
    WebsiteName.PIKIRANRAKYAT.value: PikiranRakyatCrawler(),
    WebsiteName.JPNN.value: JPNNCrawler(),
    WebsiteName.CNN.value: CNNCrawler(),
    WebsiteName.CNBC.value: CNBCCrawler(),
    WebsiteName.KOMPAS.value: KompasCrawler(),
    WebsiteName.TRIBUN.value: TribunCrawler(),
    WebsiteName.TEMPO.value: TempoCrawler(),
    WebsiteName.ANTARANEWS.value: AntaraNewsCrawler(),
    WebsiteName.KONTAN.value: KontanCrawler(),
    WebsiteName.BISNIS.value: BisnisCrawler(),
    WebsiteName.LIPUTAN6.value: LiputanEnamCrawler(),
    WebsiteName.IDXCHANNEL.value: IdxChannelCrawler(),
    WebsiteName.MEDIAINDONESIA.value: MediaIndonesiaCrawler(),
    WebsiteName.VIVA.value: VivaCrawler(),
    WebsiteName.TIRTO.value: TirtoCrawler(),
    WebsiteName.INVESTORID.value: InvestorIDCrawler(),
    WebsiteName.BERITASATU.value: BeritaSatuCrawler(),
    WebsiteName.SUARA.value: SuaraCrawler(),
    WebsiteName.KUMPARAN.value: KumparanCrawler(),
    WebsiteName.DETIK.value: DetikCrawler(),
    WebsiteName.MERDEKA.value: MerdekaCrawler(),
    WebsiteName.ERAID.value: EraIDCrawler(),
    WebsiteName.OKEZONE.value: OkezoneCrawler(),
    WebsiteName.INEWS.value: INewsCrawler(),
    WebsiteName.WARTAEKONOMI.value: WartaEkonomiCrawler(),
    WebsiteName.TVONENEWS.value: TVOneNewsCrawler(),
    WebsiteName.IDNTIMES.value: IDNTimesCrawler(),
    WebsiteName.EMITENNEWS.value: EmitennewsCrawler(),
    WebsiteName.INFOBANKNEWS.value: InfobanknewsCrawler(),
    WebsiteName.IDNFINANCIALS.value: IDNFinancialsCrawler(),
    WebsiteName.INILAH.value: InilahCrawler(),
    WebsiteName.BLOOMBERGTECHNOZ.value: BloombergTechnozCrawler(),
    WebsiteName.KATADATA.value: KatadataCrawler(),
    WebsiteName.SUARAMERDEKA.value: SuaraMerdekaCrawler(),
    WebsiteName.RRI.value: RriCrawler(),
    WebsiteName.FORTUNEIDN.value: FortuneIdnCrawler(),
    WebsiteName.METROTVNEWS.value: MetroTVNewsCrawler(),
}
