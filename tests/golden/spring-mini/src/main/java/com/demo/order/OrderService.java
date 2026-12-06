package com.demo.order;

public class OrderService {

    private final OrderRepository repository;

    public OrderService(OrderRepository repository) {
        this.repository = repository;
    }

    public Order get(String id) {
        return repository.find(id);
    }

    public Order approve(String id, ApproveRequest request) {
        Order order = repository.find(id);
        if (order.getStatus() == OrderStatus.PENDING) {
            order.setStatus(OrderStatus.APPROVED);
        }
        return order;
    }

    public Order cancel(String id) {
        Order order = repository.find(id);
        if (order.getStatus() == OrderStatus.PENDING) {
            order.setStatus(OrderStatus.CANCELLED);
        }
        return order;
    }
}
