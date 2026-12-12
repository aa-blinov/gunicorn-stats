# Службы systemd для StatsD Listener

Эта директория содержит файлы конфигурации systemd для развертывания StatsD Listener в production окружении.

## Файлы

- `statsd-listener.service` - Служба для StatsD Listener с веб-интерфейсом
- `api.service` - Служба демонстрационного приложения из корня репозитория; публикует метрики в слушатель
- `INSTALL.md` - Подробные инструкции по установке

## Быстрая установка

1. Скопируйте проект на сервер (подробности — в `INSTALL.md`).
2. Скопируйте файлы служб:
   ```bash
   sudo cp statsd-listener.service api.service /etc/systemd/system/
   sudo systemctl daemon-reload
   ```
3. Включите и запустите службы:
   ```bash
   sudo systemctl enable statsd-listener.service api.service
   sudo systemctl start statsd-listener.service
   sudo systemctl start api.service
   ```

## Особенности конфигурации

### statsd-listener.service
- Запускается от имени пользователя `apiuser`
- Слушает UDP на порту 9125 (только localhost: сокет без аутентификации)
- Веб-интерфейс на порту 5051 (только localhost)
- База данных: `/var/log/api/statsd-metrics.sqlite3`
- Логи: `/var/log/api/statsd-listener.log`
- Автоперезапуск при сбое

### api.service
- Запускает приложение из этого репозитория (`wsgi:application`) с конфигурацией `gunicorn_conf.py`
- Зависит от `statsd-listener.service` и публикует метрики на `127.0.0.1:9125`
- Пути в файле службы (`/home/apiuser/gunicorn-stats`, пользователь `apiuser`) — пример для одного развертывания; поправьте под свой сервер

## Порог записи в БД

`STATSD_LISTENER_MIN_BUSY_WORKERS` в службе слушателя по умолчанию равен `0` — в базу пишется всё. Поднимите порог под число воркеров вашего приложения, чтобы в БД оставались только периоды насыщения: порог выше числа воркеров не сработает никогда.

## Настройка переменных окружения

Переменные можно изменить в файлах служб или через systemd override:

```bash
sudo systemctl edit statsd-listener.service
```

## Мониторинг

```bash
# Статус служб
sudo systemctl status statsd-listener.service
sudo systemctl status api.service

# Логи
sudo journalctl -u statsd-listener.service -f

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
   sudo systemctl stop api.service
   sudo systemctl stop statsd-listener.service
   ```

2. Обновите код проекта

3. Перезапустите службы:
   ```bash
   sudo systemctl start statsd-listener.service
   sudo systemctl start api.service
   ```

## Откат к старой конфигурации

Если необходимо вернуться к старой службе:

```bash
sudo systemctl stop api.service
sudo systemctl stop statsd-listener.service
sudo systemctl disable api.service
sudo systemctl disable statsd-listener.service
```
