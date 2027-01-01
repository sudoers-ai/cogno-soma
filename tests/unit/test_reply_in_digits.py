"""The values a text writes in words, in digits, to be compared."""

from __future__ import annotations

import time
import unicodedata
from decimal import Decimal

import pytest

from cogno_soma.reply._in_digits import (announced_prices, day_names, days_of, hours_meant,
                                         in_digits, without_other_kinds)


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
    ("dos horas", "2 horas"), ("once dólares", "11 dólares"), ("doce pesos", "12 pesos"), ("dos días", "2 días"), ("dos mil quinientos", "2500"),
    ("treinta y dos", "32"), ("ciento doce", "112"), ("doscientos once", "211"), ("a las dos", "a las 2:00"), ("doce y media", "12:30"),
    ("once a week", "once a week"), ("dos dias 5 e 6", "dos dias 5 e 6"), ("cem dos alunos", "100 dos alunos"), ("um dos meses", "um dos meses"),
    ("doce de leite", "doce de leite"), ("uma dezena", "10"), ("uma centena de reais", "100 de reais"), ("quinze para as duas", "1:45"),
    ("dez para as 3 da tarde", "14:50 "), ("um quarto para as três", "2:45"), ("de 10 para as 11", "de 10 para as 11"), ("das 5 para as 10", "das 5 para as 10"),
    ("a quarter to three", "2:45"), ("quarter past two", "2:15"), ("las tres menos cuarto", "las 2:45"), ("las tres y cuarto", "las 3:15"),
    ("from 5 to 10", "from 5 to 10"), ("a quarter to 95", "a quarter to 95"),
], ids=str)
def test_the_words_of_a_number_that_are_other_words_too(text, digits):
    assert in_digits(text) == digits


@pytest.mark.parametrize("text,digits", [
    ("cinco de outubro de 2031", "5/10/2031"), ("October 5th, 2031", "5/10/2031"),
    ("the fifth of October", "the 5/10"), ("primeiro de março", "1/3"), ("1º de março", "1/3"),
    ("May the third", "3/5"), ("the twenty-first of May", "the 21/5"), ("twenty-first", "21"),
    ("First, the second kiln", "First, the second kiln"), ("um de maio", "1/5"), ("31 de maio", "31/5"), ("32 de maio", "32 de maio"), ("May 1", "1/5"),
    ("May 31", "31/5"), ("May 32", "May 32"),
    ("cada um de nós", "cada um de nós"), ("5.10.2031", "5/10/2031"), ("It is on 5.10.2031.", "It is on 5/10/2031."),
    ("5-10-2031", "5/10/2031"), ("É em 05-10-2031.", "É em 05/10/2031."), ("version 1.10.2031.4", "version 1.10.2031.4"), ("45 de maio", "45 de maio"),
    ("May 95", "May 95"), ("October 14h", "October 14h"), ("may 5 times", "5/5 times"),
], ids=str)
def test_the_dates(text, digits):
    assert in_digits(text) == digits


@pytest.mark.parametrize("text,digits", [
    ("às duas e meia da tarde.", "às 14:30 ."), ("2h30 da tarde", "14:30 "), ("8h da noite", "20:00 "),
    ("2 p.m.", "14:00 "), ("12 am", "0:00 am"), ("12 pm", "12:00 "), ("9 da manhã", "9:00 da manhã"),
    ("at half past two", "at 2:30"), ("seven o'clock in the evening", "19:00 "), ("30 pm", "30 pm"),
    ("meio-dia", "12:00"), ("meio dia e meia", "12:30"), ("noon", "12:00"), ("meia-noite", "0:00"),
    ("dez e quinze da noite", "22:15 "), ("9h e 45 da manhã", "9:45 da manhã"),
    ("das 14 e 15 da tarde", "das 14 e 15 da tarde"), ("de 9 e 10 da noite", "de 9 e 10 da noite"),
    ("uma da tarde", "13:00 "), ("às uma", "às 1:00"), ("uma e meia da tarde", "13:30 "),
    ("one p.m.", "13:00 "), ("one in the afternoon", "13:00 "),
    ("23 da noite", "23:00 "), ("24 da noite", "24 da noite"), ("12 e 15 da tarde", "12:15 "),
    ("13 e 15 da tarde", "13 e 15 da tarde"), ("às 24.", "às 24:00."), ("às 25.", "às 25."),
    ("às 9 e 59.", "às 9:59."), ("às 9 e 60.", "às 9 e 60."),
    ("às nove e quinze", "às 9:15"), ("às 14h e", "às 14:00 e"), ("at 10.", "at 10:00."),
    ("at 10 Friday", "at 10:00 Friday"), ("at 10 dollars", "at 10 dollars"), ("at 10 do", "at 10:00 do"), ("às 2 turmas", "às 2 turmas"), ("at 95", "at 95"),
    ("às 9 e 75", "às 9 e 75"),
], ids=str)
def test_the_hours(text, digits):
    assert in_digits(text) == digits


@pytest.mark.parametrize("text,hour,hours", [
    ("at 9", 9, (9, 21)), ("às 9:00", 9, (9,)), ("9 da manhã", 9, (9,)), ("9 a.m.", 9, (9,)), ("de manhã, às 9", 9, (9,)), ("à noite, às 9:00", 9, (21,)),
    ("tonight at 9", 9, (21,)), ("mañana a las 9", 9, (9, 21)), ("por la mañana, a las 9", 9, (9,)), ("Boa noite, é às 9", 9, (9, 21)), ("mais tarde, às 9", 9, (9, 21)),
    ("Good morning, it is at 9", 9, (9, 21)), ("das 9 da manhã às 5", 9, (9,)), ("das 9 da manhã às 5", 5, (5, 17)), ("de manhã às 9, à noite às 8", 8, (8, 20)),
    ("das 9 às 20h, à noite", 9, (9, 21)), ("meia-noite", 0, (0,)), ("at 12", 12, (12,)), ("at 14:00", 14, (14,)), ("", 11, (11, 23)),
], ids=str)
def test_which_hours_an_hour_may_be(text, hour, hours):
    assert hours_meant(text)(hour) == hours


@pytest.mark.parametrize("text,digits", [
    ("às 14:30h", "às 14:30"), ("14:30 hs", "14:30"), ("14h30min", "14:30"), ("14h30m", "14:30"), ("14 h 30 min", "14:30"),
    ("14:30:00", "14:30"), ("14.30h", "14:30"), ("custa 14.30", "custa 14.30"), ("$ 14.30 h", "$ 14.30 h"), ("14hs", "14h"),
    ("14:30 hours", "14:30"), ("às 14:30h às 16h", "às 14:30 às 16:00"), ("às 2:30h da tarde", "às 14:30 "),
    ("2031-10-05T14:30:00Z", "5/10/2031 14:30"), ("2031-10-05T14:30:00.000-03:00", "5/10/2031 14:30"),
    ("2031-10-05T14:30-03:00", "5/10/2031 14:30"), ("2031-10-05 14:30-16:00", "5/10/2031 14:30-16:00"),
    ("2031-10-05t14:30:00Z/2031-10-06T16:00:00+0000", "5/10/2031 14:30/6/10/2031 16:00"),
    ("2031-10-05/2031-10-07", "5/10/2031/7/10/2031"), ("2031/10/05", "5/10/2031"), ("20311005T143000Z", "5/10/2031 14:30"),
    ("12031-10-05", "12031-10-05"), ("2031-10-05-3", "2031-10-05-3"), ("14h 20 de novembro", "14h 20/11"),
    ("14:300", "14:300"), ("25:30h", "25:30h"), ("14:60h", "14:60h"), ("14:30 minutes", "14:30 minutes"),
], ids=str)
def test_what_a_clock_and_a_machine_write(text, digits):
    assert in_digits(text) == digits


@pytest.mark.parametrize("text,left", [
    ("it is 5/10/2031, 5/10 and $ 95", "it is ; , ;  and $ 95"), ("2031-10-05T14:30:00Z 95", "; T; Z 95"),
    ("dia 10, dias 10, 11 e 12: 95", "; , ; : 95"), ("day 32", "day 32"), ("por dia: 20", "por dia: 20"),
    ("dia 20/4/2036: 95", "; : 95"), ("day 20-04-2036 95", ";  95"), ("dia 20/4/85", "; "), ("dias 20/4/2036 e 21/4/2036", ";  e ; "), ("dia 20/4 - 1500", ";  - 1500"),
    ('{"hour": 24, "month": 12, "year": 2031, "minute": 59}', '{"; , "; , "; , "; }'),
    ('{"hour": 25, "month": 13, "year": 95, "minute": 60}', '{"hour": 25, "month": 13, "year": 95, "minute": 60}'),
    ('{"price_per_hour": 120, "window_days": 7, "roomId": 4}', '{"price_per_hour": 120, "window_; , "room; }'),
    ("room 10 and 12 seats", ";  and ; "), ("turma: 7/7 95", "turma: ;  95"), ("turma 14:30 95", "turma ;  95"), ("room 9.5", "room 9.5"), ("95\nroom 3", "95\n; "), ("10 a 12h 95", "; ;  95"),
    ("25 a 12h", "25 a ; "), ("3 lots of 60", "3 lots of 60"), ("110 270.50 1.200,00", "110 270.50 1.200,00"),
    ("at 10 in the room, at 10 dollars", ";  in the room, at 10 dollars"), ("12345-6789 95", ";  95"), ("", ""),
    ("1." * 31 + "15% 95", ";  95"), ("1." * 40 + "5% 95", "1." * 9 + ";  95"),                 # a unit takes the 64 characters before it
], ids=str)
def test_the_numbers_that_say_they_are_no_amount(text, left):
    assert without_other_kinds(text) == left


@pytest.mark.parametrize("text,prices", [
    ("A aula custa 95.", {"95"}), ("O valor é 1.200,50 na sala 3", {"1.200,50"}), ("It costs only 95", {"95"}),
    ("cuesta 95 y vale 80", {"95", "80"}), ("O valor da aula do dia 10", set()), ("The price. It is 95", set()),
    ("It is 95", set()), ("sai às 10h por 95", set()), ("sai por 95", {"95"}), ("", set()),
], ids=lambda value: value if isinstance(value, str) else "-".join(sorted(value)))
def test_the_numbers_a_word_calls_a_price(text, prices):
    assert announced_prices(text) == prices


@pytest.mark.parametrize("text,kept,counts", [
    ("São três encontros", None, {(3, "encontros")}), ("uma dúzia de peças", None, {(12, "pecas")}), ("half a dozen mugs", None, {(6, "mugs")}), ("uma dezena de peças", None, {(10, "pecas")}),
    ("dez por cento", "dez%", {(10, "%")}), ("twenty-one two-hour classes", None, {(21, "two"), (2, "hour")}), ("três\nencontros", None, {(3, "encontros")}), ("vinte e cinco peças e duas salas", None, {(25, "pecas"), (2, "salas")}),
    ("na sala três.", "na sala 3.", set()), ("são três, e bons", "são 3, e bons", set()), ('{"total": "noventa e cinco"}', '{"total": "95"}', set()), ("são 3 encontros", None, set()), ("2 mil peças", "2000 peças", set()),
    ("meia hora", None, set()), ("the fourth class", None, set()), ("the fourth of May", "the 4/5", set()), ("ao meio-dia", "ao 12:00", set()), ("às duas", "às 2:00", set()), ("uma peça", None, set())],
    ids=lambda value: str(sorted(value) if isinstance(value, set) else value))
def test_what_a_number_in_words_counts(text, kept, counts):
    found = set()
    assert in_digits(text, found) == (kept or text) and found == counts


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
    "dia 9, " * 20_000, "custa " * 20_000, "9 a " * 30_000, "sala " * 30_000, "9:" * 50_000, "+9" + " 9" * 50_000, "custa" + " " * 50_000,
    "2031-10-05T14:30:00Z" * 10_000, "14:30:" * 30_000, "10 e" + " " * 50_000, "day" + " " * 50_000,
    "1," * 20_000, "1." * 20_000, "1,00." * 10_000,
], ids=[str(n) for n in range(26)])
def test_a_long_text_is_read_once(text):
    start = time.process_time()
    in_digits(text)
    announced_prices(text)
    assert time.process_time() - start < 3
