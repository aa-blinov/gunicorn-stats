# Службы systemd для StatsD Listener

Эта директория содержит файлы конфигурации systemd для развертывания StatsD Listener в production окружении.

## Файлы

- `statsd-listener.service` - Служба для StatsD Listener с веб-интерфейсом
- `api-py36.service` - Обновленная служба API с поддержкой StatsD
- `install-services.sh` - Автоматический скрипт установки
- `INSTALL.md` - Подробные инструкции по установке
- `.env.production` - Пример переменных окружения для production

## Быстрая установка

1. Скопируйте проект на сервер
2. Запустите скрипт установки:
   ```bash
   sudo ./install-services.sh
   ```
3. Включите и запустите службы:
   ```bash
   sudo systemctl enable statsd-listener.service
   sudo systemctl enable api-py36.service
   sudo systemctl start statsd-listener.service
   sudo systemctl start api-py36.service
   ```

## Особенности конфигурации

### statsd-listener.service
- Запускается от имени пользователя `apiuser`
- Слушает UDP на порту 9125 (все интерфейсы)
- Веб-интерфейс на порту 5051 (только localhost)
- База данных: `/var/log/api/statsd-metrics.sqlite3`
- Логи: `/var/log/api/statsd-listener.log`
- Автоперезапуск при сбое

### api-py36.service
- Обновленная версия оригинальной службы API
- Добавлена переменная `STATSD_ENDPOINT=127.0.0.1:9125`
- Зависимость от `statsd-listener.service`
- Использует конфигурацию Gunicorn с поддержкой StatsD

## Настройка переменных окружения

Переменные можно изменить в файлах служб или через systemd override:

```bash
sudo systemctl edit statsd-listener.service
```

## Мониторинг

```bash
# Статус служб
sudo systemctl status statsd-listener.service
sudo systemctl status api-py36.service

# Логи
sudo journalctl -u statsd-listener.service -f
sudo journalctl -u api-py36.service -f

# Веб-интерфейс
curl http://127.0.0.1:5051/api/latest
```

## Безопасность

- Веб-интерфейс доступен только с localhost по умолчанию
- Службы запускаются с ограниченными правами
- Настроена изоляция процессов
- Логи ротируются автоматически

## Обновление

1. Остановите службы:
   ```bash
   sudo systemctl stop api-py36-with-statsd.service
   sudo systemctl stop statsd-listener.service
   ```

2. Обновите код проекта

3. Перезапустите службы:
   ```bash
   sudo systemctl start statsd-listener.service
   sudo systemctl start api-py36-with-statsd.service
   ```

## Откат к старой конфигурации

Если необходимо вернуться к старой службе:

```bash
sudo systemctl stop api-py36.service
sudo systemctl stop statsd-listener.service
sudo systemctl disable api-py36.service
sudo systemctl disable statsd-listener.service
sudo systemctl enable api-py36.service
sudo systemctl start api-py36.service
```
