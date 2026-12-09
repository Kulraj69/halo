"""AST mutation operators. Each returns mutated source or None if no site was changed."""
import ast, random
CMP = {ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt, ast.Eq: ast.NotEq, ast.NotEq: ast.Eq}
class _Base(ast.NodeTransformer):
    def __init__(self, rng, k): self.rng, self.k, self.sites, self.done = rng, k, 0, False
    def hit(self):
        i = self.sites; self.sites += 1
        if i == self.k: self.done = True; return True
        return False
class CompareFlip(_Base):
    def visit_Compare(self, n):
        self.generic_visit(n)
        if type(n.ops[0]) in CMP and self.hit(): n.ops[0] = CMP[type(n.ops[0])]()
        return n
class ConstOff(_Base):
    def visit_Constant(self, n):
        if type(n.value) is int and not isinstance(n.value, bool) and self.hit(): n.value += 1
        return n
class ArithSwap(_Base):
    M = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.FloorDiv}
    def visit_BinOp(self, n):
        self.generic_visit(n)
        if type(n.op) in self.M and self.hit(): n.op = self.M[type(n.op)]()
        return n
class BoolFlip(_Base):
    def visit_Constant(self, n):
        if isinstance(n.value, bool) and self.hit(): n.value = not n.value
        return n
class LogicSwap(_Base):
    def visit_BoolOp(self, n):
        self.generic_visit(n)
        if self.hit(): n.op = ast.Or() if isinstance(n.op, ast.And) else ast.And()
        return n
OPS = [CompareFlip, ConstOff, ArithSwap, BoolFlip, LogicSwap]
def count_sites(src, op):
    t = op(random.Random(0), -1); t.visit(ast.parse(src)); return t.sites
def mutate(src, op, k, rng=None):
    t = op(rng or random.Random(0), k); tree = t.visit(ast.parse(src))
    return ast.unparse(ast.fix_missing_locations(tree)) if t.done else None
