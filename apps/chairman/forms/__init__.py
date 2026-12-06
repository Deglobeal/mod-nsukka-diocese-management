from .diocesan_event_form import (
    DiocesanEventForm,
    DiocesanEventImagesForm,
)

__all__ = ["DiocesanEventForm", "DiocesanEventImagesForm"]

from .diocesan_news_form import (
    DiocesanNewsItemForm,
    DiocesanNewsImagesForm,
)

__all__ += ["DiocesanNewsItemForm", "DiocesanNewsImagesForm"]
