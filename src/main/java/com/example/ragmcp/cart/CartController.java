package com.example.ragmcp.cart;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class CartController {

    private final CartService cartService;

    public CartController(CartService cartService) {
        this.cartService = cartService;
    }

    @PostMapping("/api/cart/items")
    public CartItemResponse addBook(@Valid @RequestBody AddBookRequest request) {
        int quantity = cartService.addBook(request.bookId(), request.quantity());
        return new CartItemResponse(request.bookId(), quantity);
    }

    public record AddBookRequest(@NotNull @Positive Long bookId, @NotNull @Positive Integer quantity) {
    }

    public record CartItemResponse(long bookId, int quantity) {
    }
}
