"""The values a text writes in words, in digits, to be compared."""

from __future__ import annotations

import time
import unicodedata
from decimal import Decimal

import pytest

from cogno_soma.reply._in_digits import day_names, days_of, in_digits


@pytest.mark.parametrize("text,digits", [
    ("Custa noventa e cinco reais.", "Custa 95 reais."), ("NINETY-FIVE", "95"), ("sessenta", "60"),
    ("mil e duzentos", "1200"), ("dois mil quinhentos e quarenta", "2540"), ("um mil", "1000"),
    ("one hundred and five", "105"), ("two hundred thousand", "200000"), ("nineteen hundred", "1900"),
    ("a hundred", "a 100"), ("cento e vinte e cinco mil", "125000"), ("trescientos diez", "310"),
    ("três milhões", "3000000"), ("veintidós mil y uno", "22001"), ("two hundred million five thousand", "200005000"),
    ("vinte e vinte e cinco", "20 e 25"), ("cinco vinte", "5 20"), ("vinte doze", "20 12"),
    ("mil mil", "1000 1000"), ("vinte\n\ncinco", "20\n\n5"), ("vinte\ncinco", "25"), ("vinte, cinco", "20, 5"),
    ("um forno e uma aula", "um forno e uma aula"), ("uma hora", "1 hora"), ("one-day", "1-day"),
    ("cem", "100"), ("sem", "sem"), ("vinte e", "20 e"), ("e cinco", "e 5"),
    ("R$ 2,5 mil", "R$ 2500"), ("95k", "95000"), ("1.25 million", "1250000"), ("1.250 mil", "1.250 1000"),
    ("oitenta por cento", "80%"), ("12 percent", "12%"), ("meia dúzia", "6"), ("a dozen", "12"),
    ("sai por cento e vinte reais", "sai por 120 reais"), ("por cento e dez", "por 110"),
    ("cinco por cento e nada", "5% e nada"), ("três por ciento", "3%"), ("alta por cento", "alta por 100"),
    ("meia hora", "30 min"), ("noventa reais e cinco centavos", "90.05 reais"),
], ids=str)
def test_the_numbers(text, digits):
    assert in_digits(text) == digits


@pytest.mark.parametrize("text,digits", [
    ("cinco de outubro de 2031", "5/10/2031"), ("October 5th, 2031", "5/10/2031"),
    ("the fifth of October", "the 5/10"), ("primeiro de março", "1/3"), ("1º de março", "1/3"),
    ("May the third", "3/5"), ("the twenty-first of May", "the 21/5"), ("twenty-first", "21"),
    ("First, the second kiln", "First, the second kiln"), ("um de maio", "1/5"), ("31 de maio", "31/5"), ("32 de maio", "32 de maio"), ("May 1", "1/5"),
    ("May 31", "31/5"), ("May 32", "May 32"),
    ("cada um de nós", "cada um de nós"), ("5.10.2031", "5/10/2031"),
    ("5-10-2031", "5/10/2031"), ("version 1.10.2031.4", "version 1.10.2031.4"), ("45 de maio", "45 de maio"),
    ("May 95", "May 95"), ("October 14h", "October 14h"), ("may 5 times", "5/5 times"),
], ids=str)
def test_the_dates(text, digits):
    assert in_digits(text) == digits


@pytest.mark.parametrize("text,digits", [
    ("às duas e meia da tarde.", "às 14:30 ."), ("2h30 da tarde", "14:30 "), ("8h da noite", "20:00 "),
    ("2 p.m.", "14:00 "), ("12 am", "0:00 "), ("12 pm", "12:00 "), ("9 da manhã", "9:00 "),
    ("at half past two", "at 2:30"), ("seven o'clock in the evening", "19:00 "), ("30 pm", "30 pm"),
    ("meio-dia", "12:00"), ("meio dia e meia", "12:30"), ("noon", "12:00"), ("meia-noite", "0:00"),
    ("dez e quinze da noite", "22:15 "), ("9h e 45 da manhã", "9:45 "),
    ("das 14 e 15 da tarde", "das 14 e 15 da tarde"), ("de 9 e 10 da noite", "de 9 e 10 da noite"),
    ("uma da tarde", "13:00 "), ("às uma", "às 1:00"), ("uma e meia da tarde", "13:30 "),
    ("one p.m.", "13:00 "), ("one in the afternoon", "13:00 "),
    ("23 da noite", "23:00 "), ("24 da noite", "24 da noite"), ("12 e 15 da tarde", "12:15 "),
    ("13 e 15 da tarde", "13 e 15 da tarde"), ("às 24.", "às 24:00."), ("às 25.", "às 25."),
    ("às 9 e 59.", "às 9:59."), ("às 9 e 60.", "às 9 e 60."),
    ("às nove e quinze", "às 9:15"), ("às 14h e", "às 14:00 e"), ("at 10.", "at 10:00."),
    ("at 10 Friday", "at 10:00 Friday"), ("às 2 turmas", "às 2 turmas"), ("at 95", "at 95"),
    ("às 9 e 75", "às 9 e 75"),
], ids=str)
def test_the_hours(text, digits):
    assert in_digits(text) == digits


def test_the_same_letters_written_another_way():
    assert in_digits(unicodedata.normalize("NFD", "três")) == "3"
    assert in_digits("9\u200b5") == "95" and in_digits("") == ""


def test_the_days_with_no_digits():
    text = "Na sexta-feira, on Mondays, em maio, amanhã. Yesterday"
    assert day_names(text) == {("weekday", 4), ("weekday", 0), ("month", 5), ("relative", 1),
                               ("relative", -1)}
    assert day_names(text, certain=True) == {("weekday", 4), ("weekday", 0)}
    assert day_names("a segunda turma") == {("weekday", 0)} and not day_names("a segunda turma", certain=True)
    assert day_names("sábado", certain=True) == {("weekday", 5)} and not day_names("it may be")
    assert day_names("in May") == {("month", 5)} and day_names("hoje") == {("relative", 0)}


def test_the_days_of_the_dates():
    assert days_of([("date", 5, 10, 2031), ("money", Decimal(5))]) == {("month", 10), ("weekday", 6)}
    assert days_of([("date", 5, 10, None)]) == {("month", 10)}
    assert days_of([("date", 31, 2, 2031)]) == {("month", 2)}


@pytest.mark.parametrize("text", [
    "vinte " * 20_000, "e " * 50_000, "1" * 100_000, "at " * 40_000, " " * 100_000, "1 mil " * 20_000,
    "noventa e " * 20_000, "12" + " " * 50_000 + "pm", "october " * 20_000, "um " * 30_000, "e cento " * 20_000, "9 reais" + " " * 50_000,
], ids=[str(n) for n in range(12)])
def test_a_long_text_is_read_once(text):
    start = time.process_time()
    in_digits(text)
    assert time.process_time() - start < 3
