# Инструкции по установке служб systemd

## Предварительные требования

1. Создайте пользователя и группу для запуска служб:
```bash
sudo useradd -r -s /bin/false apiuser
sudo usermod -aG apiuser apiuser
```

2. Создайте директории для логов:
```bash
sudo mkdir -p /var/log/api
sudo chown apiuser:apiuser /var/log/api
sudo chmod 755 /var/log/api
```

3. Скопируйте проект на сервер:
```bash
sudo mkdir -p /home/apiuser
sudo cp -r /path/to/gunicorn-stats /home/apiuser/
sudo chown -R apiuser:apiuser /home/apiuser/gunicorn-stats
```

4. Создайте виртуальное окружение и установите зависимости (Python 3.10+):
```bash
cd /home/apiuser/gunicorn-stats
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install -r statsd-listener/requirements.txt
```

Файлы служб содержат пути `/home/apiuser/gunicorn-stats` и пользователя `apiuser` как пример одного развертывания. Если ваш сервер устроен иначе, поправьте `WorkingDirectory`, `ExecStart` и `User=` в обеих службах перед установкой.

## Установка служб

1. Скопируйте файлы служб:
```bash
sudo cp /home/apiuser/gunicorn-stats/statsd-listener/services/statsd-listener.service /etc/systemd/system/
sudo cp /home/apiuser/gunicorn-stats/statsd-listener/services/api.service /etc/systemd/system/
```

2. Установите правильные права:
```bash
sudo chmod 644 /etc/systemd/system/statsd-listener.service
sudo chmod 644 /etc/systemd/system/api.service
```

3. Перезагрузите конфигурацию systemd:
```bash
sudo systemctl daemon-reload
```

## Управление службами

### Запуск служб:
```bash
# Включить автозапуск
sudo systemctl enable statsd-listener.service
sudo systemctl enable api.service

# Запустить службы
sudo systemctl start statsd-listener.service
sudo systemctl start api.service
```

### Проверка статуса:
```bash
sudo systemctl status statsd-listener.service
sudo systemctl status api.service
```

### Просмотр логов:
```bash
# Логи StatsD listener
sudo journalctl -u statsd-listener.service -f
sudo tail -f /var/log/api/statsd-listener.log

# Логи приложения
sudo journalctl -u api.service -f
```

### Перезапуск служб:
```bash
sudo systemctl restart statsd-listener.service
sudo systemctl restart api.service
```

### Остановка служб:
```bash
sudo systemctl stop api.service
sudo systemctl stop statsd-listener.service
```

## Миграция с существующей службы

1. Остановите старую службу:
```bash
sudo systemctl stop api.service
sudo systemctl disable api.service
```

2. Сохраните бэкап старой конфигурации:
```bash
sudo cp /etc/systemd/system/api.service /etc/systemd/system/api.service.backup
```

3. Установите новые службы (см. инструкции выше)

## Доступ к веб-интерфейсу

- Локально: http://127.0.0.1:5051
- Для внешнего доступа настройте reverse proxy (nginx/apache) или SSH туннель

### Пример SSH туннеля:
```bash
ssh -L 5051:127.0.0.1:5051 user@your-server
```

## Настройка переменных окружения

Вы можете изменить настройки, отредактировав файл службы или создав override:

```bash
sudo systemctl edit statsd-listener.service
```

Добавьте:
```ini
[Service]
Environment="STATSD_LISTENER_HTTP_PORT=8080"
Environment="STATSD_LISTENER_LOG_LEVEL=DEBUG"
```

Порог `STATSD_LISTENER_MIN_BUSY_WORKERS` по умолчанию равен `0` (в базу пишется всё). Поднимите его под число воркеров вашего приложения, чтобы записывались только периоды насыщения.

## Мониторинг и отладка

### Проверка работы UDP порта:
```bash
ss -lunp | grep 9125
```

### Проверка работы HTTP порта:
```bash
curl http://127.0.0.1:5051/api/latest
```

### Тест отправки метрик:
```bash
echo "test.metric:1|c" | nc -u 127.0.0.1 9125
```

## Логротация

Создайте конфигурацию logrotate:
```bash
sudo tee /etc/logrotate.d/statsd-listener << EOF
/var/log/api/statsd-listener*.log {
    daily
    rotate 30
    compress
    delaycompress
    missingok
    notifempty
    create 644 apiuser apiuser
    postrotate
        systemctl reload statsd-listener.service > /dev/null 2>&1 || true
    endscript
}
EOF
```
