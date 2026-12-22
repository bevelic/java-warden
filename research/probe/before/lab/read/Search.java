package lab.read;

import lab.store.ItemStore;

public class Search {
    public String load() {
        return new ItemStore().read();
    }
}
