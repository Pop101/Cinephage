#include <KPluginFactory>
#include <KQuickConfigModule>
#include <QDir>
#include <QFileInfo>
#include <QProcess>
#include <QSettings>
#include <QStandardPaths>
#include <QtGlobal>

class CinephageFmhy : public KQuickConfigModule
{
    Q_OBJECT
    Q_PROPERTY(int count READ count WRITE setCount NOTIFY countChanged)
    Q_PROPERTY(bool busy READ busy NOTIFY busyChanged)
    Q_PROPERTY(QString status READ status NOTIFY statusChanged)

public:
    CinephageFmhy(QObject *parent, const KPluginMetaData &data)
        : KQuickConfigModule(parent, data)
    {
        const auto directory = QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation);
        m_config = directory + QStringLiteral("/cinephagerc");
        QSettings settings(m_config, QSettings::IniFormat);
        bool ok = false;
        const int stored = settings.value(QStringLiteral("FMHY/Count"), 5).toInt(&ok);
        m_count = ok && stored >= 1 && stored <= 50 ? stored : 5;
        setMessage(QStringLiteral("Refreshes every Sunday around 04:00 UTC."));
    }

    int count() const { return m_count; }
    bool busy() const { return m_busy; }
    QString status() const { return m_status; }

    void setCount(int value)
    {
        if (value < 1 || value > 50 || value == m_count)
            return;
        QDir().mkpath(QFileInfo(m_config).absolutePath());
        QSettings settings(m_config, QSettings::IniFormat);
        settings.setValue(QStringLiteral("FMHY/Count"), value);
        settings.sync();
        if (settings.status() != QSettings::NoError) {
            setMessage(QStringLiteral("Could not save the count. Please try again."));
            Q_EMIT countChanged();
            return;
        }
        m_count = value;
        Q_EMIT countChanged();
        setMessage(QStringLiteral("Saved. The next refresh will use %1 services.").arg(value));
    }

    Q_INVOKABLE void manageServices()
    {
        if (!QProcess::startDetached(QStringLiteral("cinephage-room"), {QStringLiteral("services")}))
            setMessage(QStringLiteral("Could not open Manage Services."));
    }

    Q_INVOKABLE void refreshNow()
    {
        if (m_busy)
            return;
        m_busy = true;
        Q_EMIT busyChanged();
        setMessage(QStringLiteral("Refreshing services..."));
        auto *process = new QProcess(this);
        connect(process, &QProcess::errorOccurred, this, [this, process](QProcess::ProcessError) {
            finish(false);
            process->deleteLater();
        });
        connect(process, qOverload<int, QProcess::ExitStatus>(&QProcess::finished),
                this, [this, process](int code, QProcess::ExitStatus exit) {
            finish(code == 0 && exit == QProcess::NormalExit);
            process->deleteLater();
        });
        process->start(QStringLiteral("systemctl"),
                       {QStringLiteral("--user"), QStringLiteral("start"),
                        QStringLiteral("cinephage-fmhy-refresh.service")});
    }

Q_SIGNALS:
    void countChanged();
    void busyChanged();
    void statusChanged();

private:
    void setMessage(const QString &message)
    {
        m_status = message;
        Q_EMIT statusChanged();
    }
    void finish(bool success)
    {
        m_busy = false;
        Q_EMIT busyChanged();
        setMessage(success ? QStringLiteral("Services refreshed.")
                           : QStringLiteral("Refresh failed. Your previous services are still available."));
    }
    QString m_config;
    QString m_status;
    int m_count = 5;
    bool m_busy = false;
};

K_PLUGIN_CLASS_WITH_JSON(CinephageFmhy, "kcm_mediacenter_cinephage_fmhy.json")
#include "fmhy_kcm.moc"
