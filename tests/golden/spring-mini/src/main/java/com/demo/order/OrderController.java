package com.demo.order;

import java.util.List;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/orders")
public class OrderController {

    private final OrderService orderService;

    public OrderController(OrderService orderService) {
        this.orderService = orderService;
    }

    @GetMapping("/{id}")
    public Order get(@PathVariable String id) {
        return orderService.get(id);
    }

    @PostMapping("/{id}/approve")
    @PreAuthorize("hasRole('FINANCE')")
    public Order approve(@PathVariable String id, @RequestBody ApproveRequest request) {
        return orderService.approve(id, request);
    }

    @PostMapping("/{id}/cancel")
    public Order cancel(@PathVariable String id) {
        return orderService.cancel(id);
    }
}
