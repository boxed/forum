# Django always localizes output since 5.0, so the DATETIME_FORMAT setting is ignored. This keeps ISO-style
# dates everywhere via FORMAT_MODULE_PATH.
DATE_FORMAT = 'Y-m-d'
TIME_FORMAT = 'H:i:s'
DATETIME_FORMAT = 'Y-m-d H:i:s'
SHORT_DATE_FORMAT = 'Y-m-d'
SHORT_DATETIME_FORMAT = 'Y-m-d H:i'
