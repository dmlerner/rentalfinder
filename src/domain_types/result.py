"""Result type for explicit error handling without exceptions.

Usage:
    def divide(a: int, b: int) -> Result[float, str]:
        if b == 0:
            return Err("division by zero")
        return Ok(a / b)

    result = divide(10, 2)
    if result.is_ok():
        print(f"Result: {result.unwrap()}")
    else:
        print(f"Error: {result.unwrap_err()}")
"""

from dataclasses import dataclass
from typing import Callable, Generic, TypeVar

T = TypeVar("T")
E = TypeVar("E")
U = TypeVar("U")


class Result(Generic[T, E]):
    """Base Result type - use Ok or Err constructors."""

    def is_ok(self) -> bool:
        raise NotImplementedError

    def is_err(self) -> bool:
        return not self.is_ok()

    def unwrap(self) -> T:
        raise NotImplementedError

    def unwrap_err(self) -> E:
        raise NotImplementedError

    def unwrap_or(self, default: T) -> T:
        raise NotImplementedError

    def map(self, f: Callable[[T], U]) -> "Result[U, E]":
        raise NotImplementedError


@dataclass(frozen=True, slots=True)
class Ok(Result[T, E]):
    """Successful result containing a value."""

    value: T

    def is_ok(self) -> bool:
        return True

    def unwrap(self) -> T:
        return self.value

    def unwrap_err(self) -> E:
        raise ValueError(f"Called unwrap_err on Ok({self.value})")

    def unwrap_or(self, default: T) -> T:
        return self.value

    def map(self, f: Callable[[T], U]) -> "Result[U, E]":
        return Ok(f(self.value))


@dataclass(frozen=True, slots=True)
class Err(Result[T, E]):
    """Failed result containing an error."""

    error: E

    def is_ok(self) -> bool:
        return False

    def unwrap(self) -> T:
        raise ValueError(str(self.error))

    def unwrap_err(self) -> E:
        return self.error

    def unwrap_or(self, default: T) -> T:
        return default

    def map(self, f: Callable[[T], U]) -> "Result[U, E]":
        return Err(self.error)
