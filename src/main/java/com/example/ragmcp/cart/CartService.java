package com.example.ragmcp.cart;

import java.util.HashMap;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

@Service
public class CartService {

    private final Map<Long, Integer> stockByBookId = Map.of(1L, 5, 2L, 3, 3L, 0);
    private final Map<Long, Integer> cartQuantityByBookId = new HashMap<>();

    /**
     * 같은 책을 다시 담으면 수량을 합산합니다. 합산 수량이 재고를 초과하면 요청을 거절합니다.
     */
    public synchronized int addBook(long bookId, int requestedQuantity) {
        Integer stock = stockByBookId.get(bookId);
        if (stock == null) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "등록된 책을 찾을 수 없습니다.");
        }

        int currentQuantity = cartQuantityByBookId.getOrDefault(bookId, 0);
        long newQuantity = (long) currentQuantity + requestedQuantity;
        if (newQuantity > stock) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "재고가 부족합니다. 장바구니에 담을 수량을 줄여 주세요.");
        }

        cartQuantityByBookId.put(bookId, (int) newQuantity);
        return (int) newQuantity;
    }
}
