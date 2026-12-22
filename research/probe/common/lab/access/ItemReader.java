package lab.access;

import lab.store.ItemStore;

public class ItemReader {
    public String fetch() {
        return new ItemStore().read();
    }
}
