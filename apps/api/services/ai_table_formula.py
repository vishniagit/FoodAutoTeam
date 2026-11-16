"""Small expression grammar; no Python evaluation, attributes or executable names."""
import json
import re
from datetime import date
from decimal import Decimal, DecimalException, ROUND_HALF_UP, localcontext

TOKEN = re.compile(r'\s*(?:(\d+(?:\.\d+)?)|\{([a-zA-Z][a-zA-Z0-9_]*)\}|("(?:[^"\\]|\\.)*")|([A-Za-z]+)|(<=|>=|!=|<>|==|[+*/%(),<>=-]))')


class FormulaError(ValueError):
    pass


class Parser:
    def __init__(self, expression):
        if not isinstance(expression, str) or not expression.strip() or len(expression) > 2000:
            raise FormulaError('Пустая или слишком длинная формула')
        self.tokens, self.i, self.depth = [], 0, 0
        offset = 0
        while offset < len(expression.rstrip()):
            match = TOKEN.match(expression, offset)
            if not match: raise FormulaError('Недопустимый символ')
            number, ref, string, name, op = match.groups()
            self.tokens.append(('number', number) if number else ('ref', ref) if ref else
                               ('string', string) if string else ('name', name.upper()) if name else ('op', op))
            offset = match.end()
        if len(self.tokens) > 512: raise FormulaError('Слишком сложная формула')

    def peek(self, value=None):
        token = self.tokens[self.i] if self.i < len(self.tokens) else ('end', '')
        return token[1] == value if value is not None else token

    def take(self, value):
        if not self.peek(value): raise FormulaError('Ожидается ' + value)
        self.i += 1

    def parse(self):
        node = self.expr()
        if self.i != len(self.tokens): raise FormulaError('Лишние символы')
        return node

    def expr(self, minimum=0):
        self.depth += 1
        if self.depth > 40: raise FormulaError('Слишком глубокая формула')
        kind, value = self.peek(); self.i += 1
        if value in ('+', '-'):
            left = ('unary', value, self.expr(40))
        elif value == '(':
            left = self.expr(); self.take(')')
        elif kind == 'number': left = ('value', Decimal(value))
        elif kind == 'string': left = ('value', json.loads(value))
        elif kind == 'ref': left = ('ref', value)
        elif kind == 'name' and value in ('TRUE', 'FALSE', 'NULL'):
            left = ('value', {'TRUE': True, 'FALSE': False, 'NULL': None}[value])
        elif kind == 'name' and value in ('IF', 'IFS', 'AND', 'OR', 'ROUND', 'SUM', 'AVG', 'CONCAT', 'LEFT', 'RIGHT',
                                         'LOWER', 'UPPER', 'TRIM', 'DATE', 'MONTH', 'YEAR', 'DAYS'):
            self.take('('); args = []
            if not self.peek(')'):
                while True:
                    args.append(self.expr())
                    if not self.peek(','): break
                    self.take(',')
            self.take(')'); left = ('call', value, args)
        else: raise FormulaError('Неизвестное выражение')
        precedences = {'=': 10, '==': 10, '!=': 10, '<>': 10, '<': 10, '>': 10, '<=': 10, '>=': 10,
                       '+': 20, '-': 20, '*': 30, '/': 30, '%': 30}
        while self.peek()[1] in precedences and precedences[self.peek()[1]] >= minimum:
            op = self.peek()[1]; self.i += 1
            left = ('binary', op, left, self.expr(precedences[op] + 1))
        self.depth -= 1
        return left


def numeric(value):
    if value is None or isinstance(value, (bool, list, dict)): raise FormulaError('Нет числового значения')
    try: result = Decimal(str(value))
    except (ValueError, DecimalException): raise FormulaError('Ожидается число') from None
    if not result.is_finite() or abs(result) > Decimal('1e24'): raise FormulaError('Число вне диапазона')
    return result


def execute(node, resolve):
    kind, value, *rest = node
    if kind == 'value': return value
    if kind == 'ref': return resolve(value)
    if kind == 'unary': return numeric(execute(rest[0], resolve)) * (-1 if value == '-' else 1)
    if kind == 'binary':
        a, b = (execute(n, resolve) for n in rest)
        if value in ('=', '==', '!=', '<>'):
            equal = a == b
            if a is not None and b is not None:
                try: equal = numeric(a) == numeric(b)
                except FormulaError: pass
            return not equal if value in ('!=', '<>') else equal
        a, b = numeric(a), numeric(b)
        if value == '+': return a + b
        if value == '-': return a - b
        if value == '*': return a * b
        if value == '/': return a / b
        if value == '%': return a % b
        if value == '<': return a < b
        if value == '>': return a > b
        if value == '<=': return a <= b
        if value == '>=': return a >= b
    args = rest[0]
    if value == 'IF':
        if len(args) != 3: raise FormulaError('IF требует три аргумента')
        return execute(args[1] if execute(args[0], resolve) else args[2], resolve)
    if value == 'IFS':
        if not args or len(args) % 2: raise FormulaError('IFS требует пары условие, значение')
        for condition, result in zip(args[::2], args[1::2]):
            if execute(condition, resolve): return execute(result, resolve)
        return None
    if value in ('AND', 'OR'):
        if not args: raise FormulaError('Нет аргументов')
        return (all if value == 'AND' else any)(bool(execute(a, resolve)) for a in args)
    values = [execute(a, resolve) for a in args]
    if value == 'CONCAT':
        result = ''.join(text(v) for v in values)
        if len(result) > 10000: raise FormulaError('Текст слишком длинный')
        return result
    if value in ('LEFT', 'RIGHT'):
        if len(values) not in (1, 2): raise FormulaError('Нужен текст и длина')
        count = integer(values[1], 0, 10000) if len(values) == 2 else 1
        return text(values[0])[:count] if value == 'LEFT' else text(values[0])[-count:] if count else ''
    if value in ('LOWER', 'UPPER', 'TRIM'):
        if len(values) != 1: raise FormulaError('Нужен один текст')
        source = text(values[0])
        return source.lower() if value == 'LOWER' else source.upper() if value == 'UPPER' else ' '.join(source.split())
    if value == 'DATE':
        if len(values) != 3: raise FormulaError('DATE требует год, месяц и день')
        return date(integer(values[0], 1, 9999), integer(values[1], 1, 12), integer(values[2], 1, 31)).isoformat()
    if value in ('MONTH', 'YEAR'):
        if len(values) != 1: raise FormulaError('Нужна дата YYYY-MM-DD')
        source = iso_date(values[0])
        return source.month if value == 'MONTH' else source.year
    if value == 'DAYS':
        if len(values) != 2: raise FormulaError('DAYS требует конечную и начальную дату')
        return (iso_date(values[0]) - iso_date(values[1])).days
    if value == 'ROUND':
        if len(values) not in (1, 2): raise FormulaError('ROUND требует один или два аргумента')
        places = numeric(values[1]) if len(values) == 2 else Decimal(0)
        if places != int(places) or abs(places) > 6: raise FormulaError('Точность от -6 до 6')
        return numeric(values[0]).quantize(Decimal(1).scaleb(-int(places)), rounding=ROUND_HALF_UP)
    flat = [numeric(v) for item in values for v in (item if isinstance(item, list) else [item])]
    if not flat: return None
    return sum(flat) / len(flat) if value == 'AVG' else sum(flat)


def text(value):
    if value is None: return ''
    if isinstance(value, str): return value
    if isinstance(value, bool): return 'TRUE' if value else 'FALSE'
    return format(value, 'f') if isinstance(value, Decimal) else str(value)


def integer(value, minimum, maximum):
    number = numeric(value)
    if number != number.to_integral_value() or not minimum <= number <= maximum: raise FormulaError('Целое вне диапазона')
    return int(number)


def iso_date(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value): raise FormulaError('Нужна дата YYYY-MM-DD')
    return date.fromisoformat(value)


def evaluate(expression, resolve):
    try:
        with localcontext() as ctx:
            ctx.prec = 32
            value = execute(Parser(expression).parse(), resolve)
            return format(numeric(value), 'f') if isinstance(value, Decimal) else value
    except (FormulaError, DecimalException, ValueError, TypeError, RecursionError):
        return '#ОШИБКА: проверьте формулу и исходные значения'
