#include <KPluginFactory>
#include <KQuickConfigModule>

class CinephageMedia : public KQuickConfigModule
{
    Q_OBJECT
public:
    CinephageMedia(QObject *parent, const KPluginMetaData &data)
        : KQuickConfigModule(parent, data)
    {
    }
};

K_PLUGIN_CLASS_WITH_JSON(CinephageMedia, "kcm_mediacenter_cinephage_media.json")
#include "media_kcm.moc"
