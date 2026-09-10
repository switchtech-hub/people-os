"""Reference choices shared across the application."""

from django.db import models
from django.utils.translation import gettext_lazy as _


class NigerianState(models.TextChoices):
    """The 36 states and the Federal Capital Territory.

    Used for an employer's PAYE registration and, from Step 2.1, for each
    person's state of residence - which is not decoration: PAYE is remitted to
    the internal revenue service of the state the employee lives in, not the one
    the employer is registered in.
    """

    ABIA = "AB", _("Abia")
    ADAMAWA = "AD", _("Adamawa")
    AKWA_IBOM = "AK", _("Akwa Ibom")
    ANAMBRA = "AN", _("Anambra")
    BAUCHI = "BA", _("Bauchi")
    BAYELSA = "BY", _("Bayelsa")
    BENUE = "BE", _("Benue")
    BORNO = "BO", _("Borno")
    CROSS_RIVER = "CR", _("Cross River")
    DELTA = "DE", _("Delta")
    EBONYI = "EB", _("Ebonyi")
    EDO = "ED", _("Edo")
    EKITI = "EK", _("Ekiti")
    ENUGU = "EN", _("Enugu")
    FCT = "FC", _("Federal Capital Territory")
    GOMBE = "GO", _("Gombe")
    IMO = "IM", _("Imo")
    JIGAWA = "JI", _("Jigawa")
    KADUNA = "KD", _("Kaduna")
    KANO = "KN", _("Kano")
    KATSINA = "KT", _("Katsina")
    KEBBI = "KE", _("Kebbi")
    KOGI = "KO", _("Kogi")
    KWARA = "KW", _("Kwara")
    LAGOS = "LA", _("Lagos")
    NASARAWA = "NA", _("Nasarawa")
    NIGER = "NI", _("Niger")
    OGUN = "OG", _("Ogun")
    ONDO = "ON", _("Ondo")
    OSUN = "OS", _("Osun")
    OYO = "OY", _("Oyo")
    PLATEAU = "PL", _("Plateau")
    RIVERS = "RI", _("Rivers")
    SOKOTO = "SO", _("Sokoto")
    TARABA = "TA", _("Taraba")
    YOBE = "YO", _("Yobe")
    ZAMFARA = "ZA", _("Zamfara")
